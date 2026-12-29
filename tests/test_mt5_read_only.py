"""Mock-based contract and safety tests for the M3 MT5 read-only adapter."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal
from types import SimpleNamespace

import pytest
from app.adapters.mt5.client import (
    BrokerSymbolMetadata,
    HistoryBatch,
    Mt5Bar,
    Mt5ReadError,
    Mt5ReadOnlyClient,
    Mt5Unavailable,
)
from app.agents.agent_01_market_data.collector import MarketDataCollector
from app.core.safety import DemoOnlyConfig, SafetyViolation
from app.data.models import Base, Instrument, InstrumentContractRevision, MarketRecord
from app.domain.contracts import MarketQuote
from app.domain.enums import AccountTradeMode, Timeframe, TradeMode
from app.services.broker_time import broker_epoch_to_utc, utc_to_broker_time
from app.services.mt5_data_bridge import (
    export_bars_csv,
    fetch_available_history,
    find_bar_gap_candidates,
    get_instrument_contract_as_of,
    ingest_available_history,
    persist_bars,
    persist_history_batch,
    persist_quote,
    persist_symbol_metadata,
    quote_is_stale,
)
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


class FakeMt5:
    ACCOUNT_TRADE_MODE_DEMO = 0
    ACCOUNT_TRADE_MODE_CONTEST = 1
    ACCOUNT_TRADE_MODE_REAL = 2
    TIMEFRAME_M5 = 5
    POSITION_TYPE_BUY = 0
    POSITION_TYPE_SELL = 1

    def __init__(
        self,
        *,
        login: int = 123456,
        trade_mode: int = 0,
        trade_allowed: bool = False,
    ) -> None:
        self.login = login
        self.trade_mode = trade_mode
        self.trade_allowed = trade_allowed
        self.shutdown_called = False
        self.initialize_calls = 0
        self.shutdown_calls = 0

    def initialize(self, **kwargs: object) -> bool:
        self.initialize_calls += 1
        return True

    def shutdown(self) -> None:
        self.shutdown_calls += 1
        self.shutdown_called = True

    def terminal_info(self) -> object:
        return SimpleNamespace(connected=True, maxbars=1000)

    def account_info(self) -> object:
        return SimpleNamespace(
            login=self.login,
            server="Broker-Demo",
            trade_mode=self.trade_mode,
            trade_allowed=self.trade_allowed,
            currency="USD",
            balance=10000.0,
            equity=10100.0,
            margin=100.0,
            margin_free=9000.0,
            margin_level=10100.0,
            profit=100.0,
            leverage=100,
        )

    def positions_get(self) -> tuple[object, ...]:
        return (
            SimpleNamespace(
                ticket=101,
                symbol="EURUSD",
                type=0,
                volume=0.1,
                price_open=1.1,
                price_current=1.101,
                sl=1.095,
                tp=1.11,
                profit=10.0,
                swap=-0.2,
                commission=-0.5,
                time=int(datetime(2026, 1, 1, tzinfo=UTC).timestamp()),
                magic=77,
                comment="fixture-position",
            ),
        )

    def orders_get(self) -> tuple[object, ...]:
        return (
            SimpleNamespace(
                ticket=202,
                symbol="EURUSD",
                type=2,
                volume_initial=0.2,
                volume_current=0.2,
                price_open=1.09,
                sl=1.08,
                tp=1.11,
                time_setup=int(datetime(2026, 1, 1, tzinfo=UTC).timestamp()),
                magic=77,
                comment="fixture-order",
            ),
        )

    def last_error(self) -> tuple[int, str]:
        return (0, "ok")

    def symbols_get(self) -> tuple[object, ...]:
        return (SimpleNamespace(name="XAUUSD"), SimpleNamespace(name="EURUSD"))

    def symbol_info(self, symbol: str) -> object:
        return SimpleNamespace(
            name=symbol,
            description="fixture",
            currency_base="EUR",
            currency_profit="USD",
            currency_margin="USD",
            trade_contract_size=100000.0,
            point=0.00001,
            digits=5,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            trade_stops_level=10,
            trade_freeze_level=0,
            trade_mode=4,
        )

    def symbol_info_tick(self, symbol: str) -> object:
        now_ms = int(datetime.now(UTC).timestamp() * 1000)
        return SimpleNamespace(time_msc=now_ms, bid=1.1, ask=1.1002)

    def copy_rates_from_pos(
        self, symbol: str, timeframe: int, start_pos: int, count: int
    ) -> tuple[object, ...]:
        later = int(datetime(2026, 1, 1, 0, 5, tzinfo=UTC).timestamp())
        earlier = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp())
        rows = (
            SimpleNamespace(
                time=later,
                open=1.1,
                high=1.2,
                low=1.0,
                close=1.15,
                tick_volume=100,
                spread=2,
                real_volume=0,
            ),
            SimpleNamespace(
                time=earlier,
                open=1.0,
                high=1.1,
                low=0.9,
                close=1.05,
                tick_volume=90,
                spread=1,
                real_volume=0,
            ),
        )
        return rows[:count]

    def copy_rates_range(
        self, symbol: str, timeframe: int, start: datetime, end: datetime
    ) -> tuple[object, ...]:
        return (
            SimpleNamespace(
                time=int(datetime(2026, 1, 1, 2, tzinfo=UTC).timestamp()),
                open=1.1,
                high=1.2,
                low=1.0,
                close=1.15,
                tick_volume=100,
                spread=2,
                real_volume=0,
            ),
        )


def config() -> DemoOnlyConfig:
    return DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=False,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )



def test_client_rejects_invalid_broker_timezone_at_construction() -> None:
    with pytest.raises(ValueError, match="MT5_BROKER_TIMEZONE"):
        Mt5ReadOnlyClient(config(), mt5_module=FakeMt5(), broker_timezone="Not/A_Real_Zone")


def test_client_initialize_false_attempts_shutdown_and_keeps_retryable_cleanup() -> None:
    class InitializeFalseAndFlakyShutdown(FakeMt5):
        def initialize(self, **kwargs: object) -> bool:
            self.initialize_calls += 1
            return False

        def shutdown(self) -> None:
            self.shutdown_calls += 1
            if self.shutdown_calls == 1:
                raise RuntimeError("cleanup after failed initialize")
            self.shutdown_called = True

    module = InitializeFalseAndFlakyShutdown()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)

    with pytest.raises(Mt5ReadError, match="initialize failed"):
        client.connect()
    with pytest.raises(Mt5Unavailable, match="not connected"):
        client.account_snapshot()

    client.close()
    assert module.shutdown_calls == 2
    assert module.shutdown_called


def test_context_manager_preserves_primary_error_when_shutdown_fails() -> None:
    class FlakyShutdown(FakeMt5):
        def shutdown(self) -> None:
            self.shutdown_calls += 1
            if self.shutdown_calls == 1:
                raise RuntimeError("temporary shutdown failure")
            self.shutdown_called = True

    module = FlakyShutdown()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)

    with pytest.raises(ValueError, match="primary operation failed") as captured:
        with client:
            raise ValueError("primary operation failed")

    assert any("cleanup also failed" in note for note in captured.value.__notes__)
    with pytest.raises(Mt5Unavailable, match="not connected"):
        client.account_snapshot()
    client.close()
    assert module.shutdown_calls == 2
    assert module.shutdown_called


def test_client_connect_is_idempotent_without_reinitializing_terminal() -> None:
    module = FakeMt5()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)

    first = client.connect()
    second = client.connect()

    assert first == second
    assert module.initialize_calls == 1
    assert module.shutdown_calls == 0
    client.close()
    assert module.shutdown_calls == 1


def test_client_close_clears_connected_state_and_retries_failed_shutdown() -> None:
    class FlakyShutdown(FakeMt5):
        def shutdown(self) -> None:
            self.shutdown_calls += 1
            if self.shutdown_calls == 1:
                raise RuntimeError("temporary shutdown failure")
            self.shutdown_called = True

    module = FlakyShutdown()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)
    client.connect()

    with pytest.raises(Mt5ReadError, match="shutdown failed"):
        client.close()
    with pytest.raises(Mt5Unavailable, match="not connected"):
        client.account_snapshot()

    client.close()
    assert module.shutdown_calls == 2
    assert module.shutdown_called


def test_client_preserves_demo_guard_error_when_cleanup_shutdown_fails() -> None:
    class FlakyShutdown(FakeMt5):
        def shutdown(self) -> None:
            self.shutdown_calls += 1
            if self.shutdown_calls == 1:
                raise RuntimeError("temporary shutdown failure")
            self.shutdown_called = True

    module = FlakyShutdown(login=999999)
    client = Mt5ReadOnlyClient(config(), mt5_module=module)

    with pytest.raises(SafetyViolation, match="login"):
        client.connect()

    with pytest.raises(Mt5Unavailable, match="not connected"):
        client.account_snapshot()
    client.close()
    assert module.shutdown_calls == 2
    assert module.shutdown_called


def test_client_connects_only_to_exact_demo_account() -> None:
    module = FakeMt5()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)
    snapshot = client.connect()
    assert snapshot.trade_mode is AccountTradeMode.DEMO
    assert client.symbols() == ("EURUSD", "XAUUSD")
    client.close()
    assert module.shutdown_called


@pytest.mark.parametrize(
    ("login", "trade_mode"),
    [(999999, 0), (123456, 2), (123456, 1)],
)
def test_client_rejects_mismatched_or_non_demo_account(login: int, trade_mode: int) -> None:
    module = FakeMt5(login=login, trade_mode=trade_mode)
    client = Mt5ReadOnlyClient(config(), mt5_module=module)
    with pytest.raises(SafetyViolation):
        client.connect()
    assert module.shutdown_called


def test_quote_and_bars_are_normalized_to_utc_decimal_contracts() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    quote = client.quote("EURUSD")
    bars = client.bars(
        "EURUSD",
        Timeframe.M5,
        datetime(2026, 1, 1, tzinfo=UTC),
        datetime(2026, 1, 2, tzinfo=UTC),
    )
    assert quote.ask > quote.bid
    assert quote.observed_at_utc.tzinfo == UTC
    assert len(bars) == 1
    assert bars[0].close == Decimal("1.15")
    assert bars[0].quality_flags == ()
    assert bars[0].available_at_utc.tzinfo == UTC
    client.close()


@pytest.mark.parametrize(
    ("utc_instant", "expected_broker_time"),
    [
        (
            datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 2, 0, tzinfo=ZoneInfo("Europe/Athens")),
        ),
        (
            datetime(2026, 7, 1, 0, 0, tzinfo=UTC),
            datetime(2026, 7, 1, 3, 0, tzinfo=ZoneInfo("Europe/Athens")),
        ),
    ],
)
def test_mt5_epoch_is_utc_and_broker_time_is_display_only(
    utc_instant: datetime, expected_broker_time: datetime
) -> None:
    epoch = int(utc_instant.timestamp())
    assert broker_epoch_to_utc(epoch, "Europe/Athens") == utc_instant
    assert utc_to_broker_time(utc_instant, "Europe/Athens") == expected_broker_time


def test_mt5_epoch_conversion_does_not_reinterpret_dst_folds_or_gaps() -> None:
    # Unix epochs are absolute UTC instants; DST ambiguity exists only when
    # interpreting naive local wall-clock values, which MT5 does not return.
    instant = datetime(2026, 10, 25, 1, 30, tzinfo=UTC)
    assert broker_epoch_to_utc(int(instant.timestamp()), "Europe/Athens") == instant


def test_broker_timezone_normalization_rejects_unknown_zone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        broker_epoch_to_utc(1_767_225_600, "Not/A_Real_Zone")


def test_history_rejects_future_dated_bars() -> None:
    class FutureRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            future = int((datetime.now(UTC) + timedelta(hours=4)).timestamp())
            return (
                SimpleNamespace(
                    time=future,
                    open=1.1,
                    high=1.2,
                    low=1.0,
                    close=1.15,
                    tick_volume=100,
                    spread=2,
                    real_volume=0,
                ),
            )

    client = Mt5ReadOnlyClient(config(), mt5_module=FutureRows())
    client.connect()
    with pytest.raises(Mt5ReadError, match="future-dated bars"):
        client.available_history("EURUSD", Timeframe.M5, max_bars=10)
    client.close()


def test_client_exposes_no_order_submission_method() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    assert not hasattr(client, "order_send")
    assert not hasattr(client, "order_check")



def test_range_history_excludes_current_forming_bar_and_uses_utc_request_times() -> None:
    now = datetime.now(UTC)
    current_open = now.replace(second=0, microsecond=0) - timedelta(minutes=now.minute % 5)
    closed_open = current_open - timedelta(minutes=5)

    class RangeRows(FakeMt5):
        def __init__(self) -> None:
            super().__init__()
            self.range_args: tuple[datetime, datetime] | None = None

        def copy_rates_range(
            self, symbol: str, timeframe: int, start: datetime, end: datetime
        ) -> tuple[object, ...]:
            self.range_args = (start, end)
            return tuple(
                SimpleNamespace(
                    time=int(open_time.timestamp()),
                    open=1.1,
                    high=1.2,
                    low=1.0,
                    close=close,
                    tick_volume=100,
                    spread=2,
                    real_volume=0,
                )
                for open_time, close in ((current_open, 1.19), (closed_open, 1.15))
            )

    module = RangeRows()
    client = Mt5ReadOnlyClient(config(), mt5_module=module, broker_timezone="Europe/Athens")
    client.connect()
    start = current_open - timedelta(minutes=10)
    end = current_open + timedelta(minutes=10)
    bars = client.bars("EURUSD", Timeframe.M5, start, end)

    assert module.range_args == (start, end)
    assert len(bars) == 1
    assert bars[0].open_time_utc == closed_open
    assert bars[0].close == Decimal("1.15")
    client.close()


def test_bar_range_requires_utc_and_positive_order() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    with pytest.raises(ValueError):
        client.bars(
            "EURUSD",
            Timeframe.M5,
            datetime(2026, 1, 1),
            datetime(2026, 1, 2, tzinfo=UTC),
        )
    with pytest.raises(ValueError):
        client.bars(
            "EURUSD",
            Timeframe.M5,
            datetime(2026, 1, 2, tzinfo=UTC),
            datetime(2026, 1, 1, tzinfo=UTC),
        )
    client.close()


def test_data_bridge_persists_broker_metadata_and_idempotent_bars() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    bars = client.bars(
        "EURUSD",
        Timeframe.M5,
        datetime(2026, 1, 1, tzinfo=UTC),
        datetime(2026, 1, 2, tzinfo=UTC),
    )
    with Session(engine) as session:
        instrument = persist_symbol_metadata(session, metadata)
        first = persist_bars(session, bars)
        second = persist_bars(session, bars)
        session.commit()
        assert instrument.asset_class == "unknown"
        assert instrument.contract_spec["contract_size"] == "100000.0"
        assert first.inserted == 1 and first.duplicates == 0
        assert second.inserted == 0 and second.duplicates == 1
        stored = session.scalars(select(MarketRecord)).one()
        assert stored.source_metadata["broker_timezone"] == "Europe/Athens"
        assert isinstance(stored.source_metadata["source_time_epoch"], int)
        assert len(session.scalars(select(Instrument)).all()) == 1
        revisions = session.scalars(select(InstrumentContractRevision)).all()
        assert len(revisions) == 1
        assert revisions[0].revision_no == 1
        assert len(revisions[0].contract_sha256 or "") == 64
    client.close()
    engine.dispose()


def test_stale_and_future_quotes_are_not_marked_fresh() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    quote = client.quote("EURUSD")
    now = quote.observed_at_utc + timedelta(seconds=30)
    assert quote_is_stale(quote, now_utc=now, max_age=timedelta(seconds=5))
    assert quote_is_stale(quote, now_utc=quote.observed_at_utc - timedelta(seconds=1))
    assert not quote_is_stale(quote, now_utc=quote.observed_at_utc + timedelta(seconds=1))
    client.close()


def test_gap_candidates_are_reported_without_claiming_session_adjustment() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    first = client.bars(
        "EURUSD",
        Timeframe.M5,
        datetime(2026, 1, 1, tzinfo=UTC),
        datetime(2026, 1, 2, tzinfo=UTC),
    )[0]
    second = type(first)(
        instrument=first.instrument,
        timeframe=first.timeframe,
        open_time_utc=first.open_time_utc + timedelta(minutes=20),
        available_at_utc=first.available_at_utc,
        open=first.open,
        high=first.high,
        low=first.low,
        close=first.close,
        tick_volume=first.tick_volume,
        spread_points=first.spread_points,
        real_volume=first.real_volume,
        quality_flags=first.quality_flags,
    )
    gaps = find_bar_gap_candidates([first, second], expected_interval=timedelta(minutes=5))
    assert len(gaps) == 1
    assert gaps[0].missing_intervals == 3
    client.close()


def test_available_history_returns_sorted_maximum_terminal_snapshot() -> None:
    module = FakeMt5()
    client = Mt5ReadOnlyClient(config(), mt5_module=module)
    client.connect()
    batch = client.available_history("EURUSD", Timeframe.M5, max_bars=2)
    assert len(batch.bars) == 2
    assert batch.bars[0].open_time_utc < batch.bars[1].open_time_utc
    assert batch.requested_max_bars == 2
    assert batch.terminal_max_bars == 1000
    assert batch.limit_reached is True
    assert batch.oldest_open_time_utc == batch.bars[0].open_time_utc
    assert batch.newest_open_time_utc == batch.bars[-1].open_time_utc
    client.close()


def test_available_history_excludes_the_current_forming_bar() -> None:
    now = datetime.now(UTC)
    current_open = now.replace(second=0, microsecond=0) - timedelta(minutes=now.minute % 5)
    closed_open = current_open - timedelta(minutes=5)

    class FormingAndClosedRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            def row(open_time: datetime, close: float) -> object:
                return SimpleNamespace(
                    time=int(open_time.timestamp()),
                    open=1.1,
                    high=1.2,
                    low=1.0,
                    close=close,
                    tick_volume=100,
                    spread=2,
                    real_volume=0,
                )

            return (row(current_open, 1.19), row(closed_open, 1.15))

    client = Mt5ReadOnlyClient(config(), mt5_module=FormingAndClosedRows(), broker_timezone="UTC")
    client.connect()
    batch = client.available_history("EURUSD", Timeframe.M5, max_bars=10)

    assert len(batch.bars) == 1
    assert batch.bars[0].open_time_utc == closed_open
    assert batch.bars[0].close == Decimal("1.15")
    client.close()


def test_history_ingestion_rejects_quality_flagged_ohlc_rows() -> None:
    class InvalidOhlcRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            rows = super().copy_rates_from_pos(symbol, timeframe, start_pos, count)
            invalid = SimpleNamespace(**{**vars(rows[0]), "high": 1.14})
            return (invalid, rows[1])

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=InvalidOhlcRows())
    client.connect()
    with Session(engine) as session:
        report = ingest_available_history(session, client, "EURUSD", Timeframe.M5, max_bars=10)
        session.commit()
        assert report.returned_bars == 2
        assert report.quality_flagged_bars == 1
        assert report.rejected_bars == 1
        assert report.inserted_bars == 1
        stored = session.scalars(select(MarketRecord)).all()
        assert len(stored) == 1
        assert stored[0].close == Decimal("1.05")
    client.close()
    engine.dispose()


def test_available_history_rejects_invalid_limit() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    with pytest.raises(ValueError):
        client.available_history("EURUSD", Timeframe.M5, max_bars=0)
    client.close()


def test_history_ingestion_persists_all_bars_and_reports_coverage() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    with Session(engine) as session:
        report = ingest_available_history(session, client, "EURUSD", Timeframe.M5, max_bars=10)
        session.commit()
        assert report.returned_bars == 2
        assert report.inserted_bars == 2
        assert report.duplicate_bars == 0
        assert report.oldest_open_time_utc is not None
        assert report.newest_open_time_utc is not None
        assert report.limit_reached is False
        again = ingest_available_history(session, client, "EURUSD", Timeframe.M5, max_bars=10)
        session.commit()
        assert again.inserted_bars == 0
        assert again.duplicate_bars == 2
        assert len(session.scalars(select(MarketRecord)).all()) == 2
    client.close()
    engine.dispose()


def test_read_only_data_remains_available_when_execution_kill_switch_is_active() -> None:
    guarded = DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=True,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )
    client = Mt5ReadOnlyClient(guarded, mt5_module=FakeMt5())
    client.connect()
    assert client.symbols() == ("EURUSD", "XAUUSD")
    client.close()


def test_available_history_rejects_duplicate_bar_timestamps() -> None:
    class DuplicateRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            row = super().copy_rates_from_pos(symbol, timeframe, start_pos, count)[0]
            return (row, row)

    client = Mt5ReadOnlyClient(config(), mt5_module=DuplicateRows())
    client.connect()
    with pytest.raises(Mt5ReadError, match="duplicate bar open timestamps"):
        client.available_history("EURUSD", Timeframe.M5, max_bars=10)
    client.close()


def test_available_history_rejects_non_finite_prices() -> None:
    class NonFiniteRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            row = super().copy_rates_from_pos(symbol, timeframe, start_pos, count)[0]
            return (SimpleNamespace(**{**vars(row), "high": float("nan")}),)

    client = Mt5ReadOnlyClient(config(), mt5_module=NonFiniteRows())
    client.connect()
    with pytest.raises(Mt5ReadError, match="non-finite"):
        client.available_history("EURUSD", Timeframe.M5, max_bars=10)
    client.close()


def test_quote_snapshots_are_append_only_and_stale_quotes_are_flagged() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    quote = MarketQuote(
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
        observed_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
        source="MetaTrader5",
    )
    received = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
    with Session(engine) as session:
        first = persist_quote(
            session, quote, received_at_utc=received, max_age=timedelta(seconds=5)
        )
        second = persist_quote(
            session, quote, received_at_utc=received, max_age=timedelta(seconds=5)
        )
        session.commit()
        record = session.scalar(select(MarketRecord).where(MarketRecord.record_kind == "tick"))
        assert first.inserted == 1 and first.duplicates == 0
        assert second.inserted == 0 and second.duplicates == 1
        assert record is not None
        assert record.bid == Decimal("1.1000")
        assert record.ask == Decimal("1.1002")
        assert record.quality_flags == ["STALE_QUOTE"]
    with Session(engine) as session:
        future_quote = MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.1000"),
            ask=Decimal("1.1002"),
            observed_at_utc=received + timedelta(seconds=1),
            source="MetaTrader5",
        )
        with pytest.raises(ValueError, match="future-dated"):
            persist_quote(session, future_quote, received_at_utc=received)
    engine.dispose()


def test_bar_persistence_keeps_tick_volume_and_spread() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    bars = client.available_history("EURUSD", Timeframe.M5, max_bars=10).bars
    with Session(engine) as session:
        persist_bars(session, bars)
        session.commit()
        records = session.scalars(select(MarketRecord)).all()
        assert records[0].tick_volume == 90
        assert records[0].spread_points == 1
    client.close()
    engine.dispose()


def test_history_normalizer_supports_numpy_structured_record_shape() -> None:
    class StructuredRow:
        def __init__(self) -> None:
            self.dtype = SimpleNamespace(
                names=(
                    "time",
                    "open",
                    "high",
                    "low",
                    "close",
                    "tick_volume",
                    "spread",
                    "real_volume",
                )
            )
            self.values = {
                "time": int(datetime(2026, 1, 1, tzinfo=UTC).timestamp()),
                "open": 1.0,
                "high": 1.1,
                "low": 0.9,
                "close": 1.05,
                "tick_volume": 10,
                "spread": 2,
                "real_volume": 0.0,
            }

        def __getitem__(self, key: str) -> object:
            return self.values[key]

    class StructuredRows(FakeMt5):
        def copy_rates_from_pos(
            self, symbol: str, timeframe: int, start_pos: int, count: int
        ) -> tuple[object, ...]:
            return (StructuredRow(),)

    client = Mt5ReadOnlyClient(config(), mt5_module=StructuredRows())
    client.connect()
    batch = client.available_history("EURUSD", Timeframe.M5, max_bars=10)
    assert len(batch.bars) == 1
    assert batch.bars[0].tick_volume == 10
    client.close()


def test_bar_persistence_rejects_impossible_high_low_range() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    valid = client.available_history("EURUSD", Timeframe.M5, max_bars=10).bars[0]
    invalid = type(valid)(
        instrument=valid.instrument,
        timeframe=valid.timeframe,
        open_time_utc=valid.open_time_utc + timedelta(minutes=5),
        available_at_utc=valid.available_at_utc,
        open=valid.open,
        high=Decimal("0.8"),
        low=Decimal("1.0"),
        close=valid.close,
        tick_volume=valid.tick_volume,
        spread_points=valid.spread_points,
        real_volume=valid.real_volume,
        quality_flags=("OHLC_HIGH_INVALID", "OHLC_LOW_INVALID"),
    )
    with Session(engine) as session:
        result = persist_bars(session, [invalid])
        session.commit()
        assert result.inserted == 0
        assert result.duplicates == 0
        assert result.rejected == 1
        assert session.scalars(select(MarketRecord)).all() == []
    client.close()
    engine.dispose()


def test_csv_export_streams_persisted_bars_and_protects_existing_file(tmp_path) -> None:
    import csv

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    bars = client.available_history("EURUSD", Timeframe.M5, max_bars=10).bars
    output = tmp_path / "exports" / "eurusd_m5.csv"
    with Session(engine) as session:
        persist_bars(session, bars)
        session.commit()
        report = export_bars_csv(session, "EURUSD", Timeframe.M5, output)
        assert report.rows_exported == 2
        assert report.oldest_open_time_utc == bars[0].open_time_utc
        assert report.newest_open_time_utc == bars[1].open_time_utc
        with output.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 2
        assert rows[0]["tick_volume"] == "90"
        assert rows[0]["spread_points"] == "1"
        assert Decimal(rows[0]["real_volume"]) == Decimal("0")
        with pytest.raises(FileExistsError):
            export_bars_csv(session, "EURUSD", Timeframe.M5, output)
    client.close()
    engine.dispose()


def test_agent_1_collects_requested_symbols_and_timeframes_transactionally() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    collector = MarketDataCollector(client)
    with Session(engine) as session:
        reports = collector.collect(
            session,
            symbols=("EURUSD",),
            timeframes=(Timeframe.M5,),
            max_bars=10,
        )
        assert len(reports) == 1
        assert reports[0].returned_bars == 2
        assert reports[0].inserted_bars == 2
        session.commit()
    with Session(engine) as session:
        assert len(session.scalars(select(MarketRecord)).all()) == 2
    client.close()
    engine.dispose()


def test_agent_1_rejects_duplicate_symbols_and_invalid_history_limit() -> None:
    collector = MarketDataCollector(client=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unique"):
        collector.collect(
            object(),
            symbols=("EURUSD", "EURUSD"),
            timeframes=(Timeframe.M5,),
        )  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="between 1 and 2000000"):
        collector.collect(
            object(),
            symbols=("EURUSD",),
            timeframes=(Timeframe.M5,),
            max_bars=0,
        )  # type: ignore[arg-type]


def test_read_only_client_exposes_account_metrics_positions_and_orders() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metrics = client.account_metrics()
    positions = client.positions()
    orders = client.orders()

    assert metrics.login == 123456
    assert metrics.currency == "USD"
    assert metrics.equity == Decimal("10100.0")
    assert metrics.free_margin == Decimal("9000.0")
    assert len(positions) == 1
    assert positions[0].side == "BUY"
    assert positions[0].stop_loss == Decimal("1.095")
    assert positions[0].commission == Decimal("-0.5")
    assert len(orders) == 1
    assert orders[0].ticket == 202
    assert orders[0].volume_current == Decimal("0.2")
    assert not hasattr(client, "order_send")
    client.close()


def test_bar_ingestion_appends_closed_revision_without_mutating_legacy_partial() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    bar = client.available_history("EURUSD", Timeframe.M5, max_bars=10).bars[0]
    record_key = f"mt5:{bar.instrument}:{bar.timeframe.value}:{bar.open_time_utc.isoformat()}"
    legacy_available_at = bar.open_time_utc + timedelta(minutes=2)

    with Session(engine) as session:
        legacy = MarketRecord(
            record_key=record_key,
            revision_no=1,
            record_kind="bar",
            instrument=bar.instrument,
            timeframe=bar.timeframe.value,
            event_time_utc=bar.open_time_utc,
            available_at_utc=legacy_available_at,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close - Decimal("0.01"),
            volume=bar.real_volume,
            tick_volume=bar.tick_volume,
            spread_points=bar.spread_points,
            source="legacy-mt5",
            quality_flags=[],
            source_metadata={},
        )
        session.add(legacy)
        session.commit()

        first = persist_bars(session, [bar])
        session.commit()
        revisions = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key == record_key)
            .order_by(MarketRecord.revision_no)
        ).all()

        assert first.inserted == 0
        assert first.revised == 1
        assert first.duplicates == 0
        assert len(revisions) == 2
        assert revisions[0].close == bar.close - Decimal("0.01")
        assert revisions[0].source_metadata == {}
        assert revisions[1].close == bar.close
        assert revisions[1].revision_no == 2
        assert revisions[1].source_metadata["bar_status"] == "closed"
        assert revisions[1].source_metadata["revision_reason"] == "broker_correction"

        second = persist_bars(session, [bar])
        session.commit()
        assert second.inserted == 0
        assert second.revised == 0
        assert second.duplicates == 1
        stored_revisions = session.scalars(
            select(MarketRecord).where(MarketRecord.record_key == record_key)
        ).all()
        assert stored_revisions == revisions

    client.close()
    engine.dispose()


def test_bar_ingestion_marks_identical_legacy_row_as_closed_revision() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    bar = client.available_history("EURUSD", Timeframe.M5, max_bars=10).bars[0]
    record_key = f"mt5:{bar.instrument}:{bar.timeframe.value}:{bar.open_time_utc.isoformat()}"

    with Session(engine) as session:
        session.add(
            MarketRecord(
                record_key=record_key,
                revision_no=1,
                record_kind="bar",
                instrument=bar.instrument,
                timeframe=bar.timeframe.value,
                event_time_utc=bar.open_time_utc,
                available_at_utc=bar.open_time_utc + timedelta(minutes=2),
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.real_volume,
                tick_volume=bar.tick_volume,
                spread_points=bar.spread_points,
                source="legacy-mt5",
                quality_flags=[],
                source_metadata={},
            )
        )
        session.commit()

        result = persist_bars(session, [bar])
        session.commit()
        rows = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key == record_key)
            .order_by(MarketRecord.revision_no)
        ).all()

        assert result.revised == 1
        assert result.inserted == 0
        assert len(rows) == 2
        assert rows[0].source_metadata == {}
        assert rows[1].source_metadata["bar_status"] == "closed"
        assert rows[1].source_metadata["revision_reason"] == "closed_bar_reconciliation"

    client.close()
    engine.dispose()


def test_read_only_mt5_access_remains_available_when_trading_is_disabled() -> None:
    module = FakeMt5(trade_allowed=False)
    client = Mt5ReadOnlyClient(config(), mt5_module=module)
    snapshot = client.connect()

    assert snapshot.trade_mode is AccountTradeMode.DEMO
    assert snapshot.trade_allowed is False
    assert client.account_metrics().equity == Decimal("10100.0")
    client.close()


def test_history_fetch_rejects_broker_metadata_symbol_mismatch() -> None:
    class WrongSymbolMetadata(FakeMt5):
        def symbol_info(self, symbol: str) -> object:
            item = super().symbol_info(symbol)
            item.name = "XAUUSD"
            return item

    client = Mt5ReadOnlyClient(config(), mt5_module=WrongSymbolMetadata())
    client.connect()
    with pytest.raises(ValueError, match="metadata symbol"):
        fetch_available_history(client, "EURUSD", Timeframe.M5, max_bars=10)
    client.close()


def test_history_fetch_rejects_batch_envelope_identity_mismatch() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()

    class WrongBatchClient:
        def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
            return metadata

        def available_history(
            self,
            symbol: str,
            timeframe: Timeframe,
            *,
            max_bars: int,
        ) -> HistoryBatch:
            return HistoryBatch(
                instrument="XAUUSD",
                timeframe=timeframe,
                bars=(),
                requested_max_bars=max_bars,
                terminal_max_bars=1000,
                limit_reached=False,
            )

    with pytest.raises(ValueError, match="batch instrument"):
        fetch_available_history(WrongBatchClient(), "EURUSD", Timeframe.M5, max_bars=10)  # type: ignore[arg-type]


def test_history_persistence_rejects_bar_identity_mismatch_before_database_writes() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()
    opened = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)
    bar = Mt5Bar(
        instrument="XAUUSD",
        timeframe=Timeframe.M5,
        open_time_utc=opened,
        available_at_utc=opened + timedelta(minutes=5),
        open=Decimal("2600"),
        high=Decimal("2601"),
        low=Decimal("2599"),
        close=Decimal("2600.5"),
        tick_volume=10,
        spread_points=2,
        real_volume=Decimal("0"),
        quality_flags=(),
    )
    batch = HistoryBatch(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=(bar,),
        requested_max_bars=10,
        terminal_max_bars=1000,
        limit_reached=False,
    )

    with Session(engine) as session:
        with pytest.raises(ValueError, match="bar identity"):
            persist_history_batch(session, "EURUSD", Timeframe.M5, metadata, batch)
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 0

    engine.dispose()


def test_contract_spec_revisions_are_idempotent_and_point_in_time() -> None:
    from dataclasses import replace

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    original = client.symbol_metadata("EURUSD")
    changed = replace(original, contract_size=Decimal("25000"))
    first_seen = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    repeated_seen = first_seen + timedelta(hours=1)
    changed_seen = first_seen + timedelta(hours=2)

    with Session(engine) as session:
        instrument = persist_symbol_metadata(session, original, now_utc=first_seen)
        session.commit()
        persist_symbol_metadata(session, original, now_utc=repeated_seen)
        session.commit()
        persist_symbol_metadata(session, changed, now_utc=changed_seen)
        session.commit()

        revisions = session.scalars(
            select(InstrumentContractRevision)
            .where(InstrumentContractRevision.instrument_id == instrument.id)
            .order_by(InstrumentContractRevision.revision_no)
        ).all()
        assert [revision.revision_no for revision in revisions] == [1, 2]
        assert revisions[0].contract_spec["contract_size"] == "100000.0"
        assert revisions[1].contract_spec["contract_size"] == "25000"
        assert revisions[0].contract_sha256 != revisions[1].contract_sha256

        before_first = get_instrument_contract_as_of(
            session, "EURUSD", as_of_utc=first_seen - timedelta(seconds=1)
        )
        at_original = get_instrument_contract_as_of(session, "EURUSD", as_of_utc=repeated_seen)
        at_changed = get_instrument_contract_as_of(session, "EURUSD", as_of_utc=changed_seen)
        assert before_first is None
        assert at_original is not None and at_original.revision_no == 1
        assert at_changed is not None and at_changed.revision_no == 2
        assert at_original.contract_spec["contract_size"] == "100000.0"
        assert at_changed.contract_spec["contract_size"] == "25000"

    client.close()
    engine.dispose()


def test_contract_spec_persistence_requires_utc_observation_time() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")

    with Session(engine) as session:
        with pytest.raises(ValueError, match="UTC-aware"):
            persist_symbol_metadata(
                session,
                metadata,
                now_utc=datetime(2026, 12, 20, 10, 0),
            )
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(InstrumentContractRevision)).all()) == 0

    client.close()
    engine.dispose()


def test_history_persistence_rejects_out_of_order_bars_before_database_writes() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()
    first_open = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)

    def make_bar(opened: datetime, available: datetime) -> Mt5Bar:
        return Mt5Bar(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            open_time_utc=opened,
            available_at_utc=available,
            open=Decimal("1.10000"),
            high=Decimal("1.10100"),
            low=Decimal("1.09900"),
            close=Decimal("1.10050"),
            tick_volume=10,
            spread_points=2,
            real_volume=Decimal("0"),
            quality_flags=(),
        )

    batch = HistoryBatch(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=(
            make_bar(first_open + timedelta(minutes=5), first_open + timedelta(minutes=10)),
            make_bar(first_open, first_open + timedelta(minutes=5)),
        ),
        requested_max_bars=10,
        terminal_max_bars=1000,
        limit_reached=False,
    )
    with Session(engine) as session:
        with pytest.raises(ValueError, match="strictly chronological and unique"):
            persist_history_batch(session, "EURUSD", Timeframe.M5, metadata, batch)
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 0

    engine.dispose()


def test_history_persistence_rejects_duplicate_bar_timestamps_before_database_writes() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()
    opened = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)

    def make_bar(available: datetime) -> Mt5Bar:
        return Mt5Bar(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            open_time_utc=opened,
            available_at_utc=available,
            open=Decimal("1.10000"),
            high=Decimal("1.10100"),
            low=Decimal("1.09900"),
            close=Decimal("1.10050"),
            tick_volume=10,
            spread_points=2,
            real_volume=Decimal("0"),
            quality_flags=(),
        )

    batch = HistoryBatch(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=(
            make_bar(opened + timedelta(minutes=5)),
            make_bar(opened + timedelta(minutes=6)),
        ),
        requested_max_bars=10,
        terminal_max_bars=1000,
        limit_reached=False,
    )
    with Session(engine) as session:
        with pytest.raises(ValueError, match="strictly chronological and unique"):
            persist_history_batch(session, "EURUSD", Timeframe.M5, metadata, batch)
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 0

    engine.dispose()


def test_history_fetch_rejects_batch_limit_that_differs_from_request() -> None:
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()

    class WrongLimitClient:
        def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
            return metadata

        def available_history(
            self,
            symbol: str,
            timeframe: Timeframe,
            *,
            max_bars: int,
        ) -> HistoryBatch:
            return HistoryBatch(
                instrument=symbol,
                timeframe=timeframe,
                bars=(),
                requested_max_bars=max_bars - 1,
                terminal_max_bars=1000,
                limit_reached=False,
            )

    with pytest.raises(ValueError, match="requested limit"):
        fetch_available_history(WrongLimitClient(), "EURUSD", Timeframe.M5, max_bars=10)  # type: ignore[arg-type]


def test_history_persistence_rejects_non_utc_bar_timestamps_before_database_writes() -> None:
    from datetime import timezone

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    client = Mt5ReadOnlyClient(config(), mt5_module=FakeMt5())
    client.connect()
    metadata = client.symbol_metadata("EURUSD")
    client.close()
    opened = datetime(2026, 12, 27, 8, 0, tzinfo=timezone(timedelta(hours=2)))
    available = datetime(2026, 12, 27, 7, 5, tzinfo=UTC)
    bar = Mt5Bar(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        open_time_utc=opened,
        available_at_utc=available,
        open=Decimal("1.10000"),
        high=Decimal("1.10100"),
        low=Decimal("1.09900"),
        close=Decimal("1.10050"),
        tick_volume=10,
        spread_points=2,
        real_volume=Decimal("0"),
        quality_flags=(),
    )
    batch = HistoryBatch(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=(bar,),
        requested_max_bars=10,
        terminal_max_bars=1000,
        limit_reached=False,
    )
    with Session(engine) as session:
        with pytest.raises(ValueError, match="must be UTC-aware"):
            persist_history_batch(session, "EURUSD", Timeframe.M5, metadata, batch)
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 0

    engine.dispose()
