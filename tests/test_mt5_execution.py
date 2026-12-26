"""Mock-based tests for the one-shot demo-only MT5 execution adapter."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from app.adapters.mt5.execution import (
    Mt5ExecutionClient,
    Mt5ExecutionUnknown,
    Mt5OrderRejected,
)
from app.core.safety import DemoOnlyConfig, SafetyViolation
from app.domain.contracts import TradeDecision
from app.domain.enums import DecisionAction, TradeMode

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _config() -> DemoOnlyConfig:
    return DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=False,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )


def _proposal(
    *,
    stop: Decimal = Decimal("1.0987"),
    data_as_of: datetime = NOW - timedelta(seconds=3),
) -> TradeDecision:
    return TradeDecision(
        message_id="proposal-execution-1",
        correlation_id="cycle-execution-1",
        created_at_utc=NOW - timedelta(seconds=2),
        data_as_of_utc=data_as_of,
        instrument="EURUSD",
        model_version="test-model",
        strategy_version="atr-levels-v1",
        action=DecisionAction.BUY,
        thesis="M5 and M15 agree.",
        entry_price=Decimal("1.1002"),
        stop_loss=stop,
        take_profit=Decimal("1.1032"),
        expires_at_utc=NOW + timedelta(seconds=60),
    )


class FakeExecutionMt5:
    ACCOUNT_TRADE_MODE_DEMO = 0
    ACCOUNT_TRADE_MODE_REAL = 2
    ACCOUNT_TRADE_MODE_CONTEST = 1
    SYMBOL_TRADE_MODE_FULL = 4
    SYMBOL_TRADE_MODE_LONGONLY = 1
    SYMBOL_TRADE_MODE_SHORTONLY = 2
    SYMBOL_FILLING_FOK = 1
    SYMBOL_FILLING_IOC = 2
    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_RETURN = 2
    ORDER_TIME_GTC = 0
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    TRADE_ACTION_DEAL = 1
    TRADE_RETCODE_DONE = 10009
    TRADE_RETCODE_DONE_PARTIAL = 10010
    TRADE_RETCODE_PLACED = 10008

    def __init__(
        self,
        *,
        trade_mode: int = 0,
        check_retcode: int = 0,
        send_none: bool = False,
        include_position: bool = True,
        quote_time: datetime = NOW,
        trade_allowed: bool = True,
    ) -> None:
        self.trade_mode = trade_mode
        self.check_retcode = check_retcode
        self.send_none = send_none
        self.include_position = include_position
        self.quote_time = quote_time
        self.trade_allowed = trade_allowed
        self.last_request: dict[str, object] | None = None
        self.order_send_calls = 0
        self.shutdown_called = False

    def initialize(self, **kwargs: object) -> bool:
        return True

    def shutdown(self) -> None:
        self.shutdown_called = True

    def terminal_info(self) -> object:
        return SimpleNamespace(connected=True)

    def account_info(self) -> object:
        return SimpleNamespace(
            login=123456,
            server="Broker-Demo",
            trade_mode=self.trade_mode,
            trade_allowed=self.trade_allowed,
        )

    def last_error(self) -> tuple[int, str]:
        return (0, "ok")

    def symbol_info(self, symbol: str) -> object:
        return SimpleNamespace(
            name=symbol,
            trade_mode=self.SYMBOL_TRADE_MODE_FULL,
            trade_tick_size=0.0001,
            point=0.00001,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            trade_stops_level=10,
            filling_mode=0,
        )

    def symbol_info_tick(self, symbol: str) -> object:
        return SimpleNamespace(
            time_msc=int(self.quote_time.timestamp() * 1000),
            bid=1.1000,
            ask=1.1002,
        )

    def order_check(self, request: dict[str, object]) -> object:
        return SimpleNamespace(retcode=self.check_retcode, comment="check")

    def order_send(self, request: dict[str, object]) -> object | None:
        self.order_send_calls += 1
        self.last_request = request
        if self.send_none:
            return None
        return SimpleNamespace(
            retcode=self.TRADE_RETCODE_DONE,
            order=111,
            deal=222,
            position=333,
            volume=request["volume"],
            price=request["price"],
            comment="done",
        )

    def positions_get(self, *, ticket: int | None = None, symbol: str | None = None):
        if not self.include_position or self.last_request is None:
            return ()
        if ticket not in (None, 333):
            return ()
        return (
            SimpleNamespace(
                ticket=333,
                symbol="EURUSD",
                type=self.ORDER_TYPE_BUY,
                volume=0.1,
                price_open=1.1002,
                price_current=1.1010,
                sl=self.last_request["sl"],
                tp=self.last_request["tp"],
                magic=self.last_request["magic"],
                comment=self.last_request["comment"],
            ),
        )


def _client(module: FakeExecutionMt5) -> Mt5ExecutionClient:
    client = Mt5ExecutionClient(_config(), mt5_module=module, broker_timezone="UTC")
    client.connect()
    return client


def test_mt5_execution_submits_once_with_both_protective_levels() -> None:
    module = FakeExecutionMt5()
    client = _client(module)
    result = client.submit_market_order(
        _proposal(),
        volume=Decimal("0.1"),
        now_utc=NOW + timedelta(seconds=1),
        idempotency_key="a" * 64,
    )

    assert result.status == "FILLED"
    assert result.protection_verified is True
    assert result.order_ticket == 111
    assert result.deal_ticket == 222
    assert module.order_send_calls == 1
    assert module.last_request is not None
    assert module.last_request["sl"] == 1.0987
    assert module.last_request["tp"] == 1.1032
    assert module.last_request["volume"] == 0.1
    client.close()


def test_mt5_execution_order_check_rejection_never_sends() -> None:
    module = FakeExecutionMt5(check_retcode=10016)
    client = _client(module)
    with pytest.raises(Mt5OrderRejected, match="order_check rejected"):
        client.submit_market_order(
            _proposal(),
            volume=Decimal("0.1"),
            now_utc=NOW + timedelta(seconds=1),
            idempotency_key="b" * 64,
        )
    assert module.order_send_calls == 0
    client.close()


def test_mt5_execution_ambiguous_send_is_not_retried() -> None:
    module = FakeExecutionMt5(send_none=True)
    client = _client(module)
    with pytest.raises(Mt5ExecutionUnknown, match="reconcile before retry"):
        client.submit_market_order(
            _proposal(),
            volume=Decimal("0.1"),
            now_utc=NOW + timedelta(seconds=1),
            idempotency_key="c" * 64,
        )
    assert module.order_send_calls == 1
    client.close()


def test_mt5_execution_rejects_live_account_before_order_send() -> None:
    module = FakeExecutionMt5(trade_mode=2)
    client = Mt5ExecutionClient(_config(), mt5_module=module, broker_timezone="UTC")
    with pytest.raises(SafetyViolation):
        client.connect()
    assert module.order_send_calls == 0
    assert module.shutdown_called


def test_mt5_execution_rejects_stale_quote_and_wrong_side_stop() -> None:
    stale = FakeExecutionMt5(quote_time=NOW - timedelta(seconds=10))
    client = _client(stale)
    with pytest.raises(Mt5OrderRejected, match="stale or future"):
        client.submit_market_order(
            _proposal(data_as_of=NOW - timedelta(seconds=20)),
            volume=Decimal("0.1"),
            now_utc=NOW,
            idempotency_key="d" * 64,
        )
    assert stale.order_send_calls == 0
    client.close()

    wrong_stop = FakeExecutionMt5()
    client = _client(wrong_stop)
    with pytest.raises(Mt5OrderRejected, match="wrong side"):
        client.submit_market_order(
            _proposal(stop=Decimal("1.1001")),
            volume=Decimal("0.1"),
            now_utc=NOW + timedelta(seconds=1),
            idempotency_key="e" * 64,
        )
    assert wrong_stop.order_send_calls == 0
    client.close()


def test_mt5_execution_flags_missing_protective_levels_after_fill() -> None:
    module = FakeExecutionMt5(include_position=False)
    client = _client(module)
    result = client.submit_market_order(
        _proposal(),
        volume=Decimal("0.1"),
        now_utc=NOW + timedelta(seconds=1),
        idempotency_key="f" * 64,
    )
    assert result.status == "FILLED"
    assert result.protection_verified is False
    assert module.order_send_calls == 1
    client.close()


def test_mt5_execution_rejects_disabled_account_trading_permission() -> None:
    module = FakeExecutionMt5(trade_allowed=False)
    client = Mt5ExecutionClient(_config(), mt5_module=module, broker_timezone="UTC")

    with pytest.raises(SafetyViolation, match="trading permission is disabled"):
        client.connect()

    assert module.order_send_calls == 0
    assert module.shutdown_called

