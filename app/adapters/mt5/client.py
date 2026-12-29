"""Read-only MetaTrader 5 terminal adapter.

The vendor package is imported lazily so CI and non-Windows development do not
require MetaTrader 5. This module deliberately exposes no order methods.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from importlib import import_module
from typing import Any
from zoneinfo import ZoneInfo

from app.core.safety import AccountSnapshot, DemoOnlyConfig, DemoOnlyGuard
from app.data.quality import validate_ohlc
from app.domain.contracts import MarketQuote
from app.domain.enums import AccountTradeMode, Timeframe
from app.services.broker_time import (
    DEFAULT_BROKER_TIMEZONE,
    broker_epoch_to_utc,
    utc_to_broker_time,
)


class Mt5Unavailable(RuntimeError):
    """The MetaTrader5 Python package or terminal is unavailable."""


class Mt5ReadError(RuntimeError):
    """A read-only terminal operation failed or returned unusable data."""


def _value(record: object, key: str, default: Any = None) -> Any:
    if isinstance(record, Mapping):
        return record.get(key, default)
    field_names = getattr(getattr(record, "dtype", None), "names", None)
    if field_names is not None and key in field_names:
        return record[key]  # type: ignore[index]
    return getattr(record, key, default)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise Mt5ReadError(f"MT5 returned a non-numeric value for {value!r}") from exc
    if not result.is_finite():
        raise Mt5ReadError("MT5 returned a non-finite numeric value")
    return result


def _required_decimal(value: Any, field: str) -> Decimal:
    result = _decimal(value)
    if result is None:
        raise Mt5ReadError(f"MT5 did not provide required field {field}")
    return result


@dataclass(frozen=True, slots=True)
class BrokerSymbolMetadata:
    symbol: str
    description: str | None
    base_currency: str | None
    profit_currency: str | None
    margin_currency: str | None
    contract_size: Decimal | None
    point: Decimal | None
    digits: int | None
    tick_size: Decimal | None
    tick_value: Decimal | None
    volume_min: Decimal | None
    volume_max: Decimal | None
    volume_step: Decimal | None
    stops_level_points: int | None
    freeze_level_points: int | None
    trade_mode: int | None

    def to_record(self) -> dict[str, Any]:
        return {
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in (
                ("symbol", self.symbol),
                ("description", self.description),
                ("base_currency", self.base_currency),
                ("profit_currency", self.profit_currency),
                ("margin_currency", self.margin_currency),
                ("contract_size", self.contract_size),
                ("point", self.point),
                ("digits", self.digits),
                ("tick_size", self.tick_size),
                ("tick_value", self.tick_value),
                ("volume_min", self.volume_min),
                ("volume_max", self.volume_max),
                ("volume_step", self.volume_step),
                ("stops_level_points", self.stops_level_points),
                ("freeze_level_points", self.freeze_level_points),
                ("trade_mode", self.trade_mode),
            )
        }


@dataclass(frozen=True, slots=True)
class Mt5AccountMetrics:
    login: int
    server: str
    currency: str
    balance: Decimal
    equity: Decimal
    margin: Decimal
    free_margin: Decimal
    margin_level: Decimal | None
    floating_profit: Decimal
    leverage: int
    observed_at_utc: datetime


@dataclass(frozen=True, slots=True)
class Mt5TerminalSnapshot:
    connected: bool
    name: str | None
    company: str | None
    path: str | None
    data_path: str | None
    build: int | None
    max_bars: int | None
    package_version: str | None
    terminal_version: tuple[int, ...] | None
    broker_timezone: str


@dataclass(frozen=True, slots=True)
class Mt5PositionSnapshot:
    ticket: int
    symbol: str
    side: str
    volume: Decimal
    price_open: Decimal
    price_current: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    profit: Decimal
    swap: Decimal
    commission: Decimal
    opened_at_utc: datetime
    magic: int
    comment: str


@dataclass(frozen=True, slots=True)
class Mt5OrderSnapshot:
    ticket: int
    symbol: str
    order_type: int
    volume_initial: Decimal
    volume_current: Decimal
    price_open: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    setup_at_utc: datetime
    magic: int
    comment: str


@dataclass(frozen=True, slots=True)
class Mt5Bar:
    instrument: str
    timeframe: Timeframe
    open_time_utc: datetime
    available_at_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_volume: int
    spread_points: int
    real_volume: Decimal
    quality_flags: tuple[str, ...]
    source_time_epoch: int | None = None
    broker_open_time: datetime | None = None
    broker_timezone: str = DEFAULT_BROKER_TIMEZONE


@dataclass(frozen=True, slots=True)
class HistoryBatch:
    """One bounded snapshot of all history exposed by the connected terminal."""

    instrument: str
    timeframe: Timeframe
    bars: tuple[Mt5Bar, ...]
    requested_max_bars: int
    terminal_max_bars: int | None
    limit_reached: bool

    @property
    def oldest_open_time_utc(self) -> datetime | None:
        return self.bars[0].open_time_utc if self.bars else None

    @property
    def newest_open_time_utc(self) -> datetime | None:
        return self.bars[-1].open_time_utc if self.bars else None


_TIMEFRAME_NAMES = {
    Timeframe.M1: "TIMEFRAME_M1",
    Timeframe.M5: "TIMEFRAME_M5",
    Timeframe.M15: "TIMEFRAME_M15",
    Timeframe.M30: "TIMEFRAME_M30",
    Timeframe.H1: "TIMEFRAME_H1",
    Timeframe.H4: "TIMEFRAME_H4",
    Timeframe.D1: "TIMEFRAME_D1",
    Timeframe.W1: "TIMEFRAME_W1",
}
_TIMEFRAME_INTERVALS = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(days=7),
}

_MAX_HISTORY_BARS = 2_000_000


class Mt5ReadOnlyClient:
    """Inspect only a positively identified demo terminal."""

    def __init__(
        self,
        config: DemoOnlyConfig,
        *,
        mt5_module: Any | None = None,
        terminal_path: str | None = None,
        broker_timezone: str = DEFAULT_BROKER_TIMEZONE,
    ) -> None:
        self._config = config
        self._mt5 = mt5_module
        self._terminal_path = terminal_path
        try:
            ZoneInfo(broker_timezone)
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"MT5_BROKER_TIMEZONE is not a valid IANA timezone: {broker_timezone}"
            ) from exc
        self._broker_timezone = broker_timezone
        self._connected = False
        self._initialized = False

    def _module(self) -> Any:
        if self._mt5 is None:
            try:
                self._mt5 = import_module("MetaTrader5")
            except ImportError as exc:
                raise Mt5Unavailable(
                    "MetaTrader5 package is not installed; install it on the target Windows PC"
                ) from exc
        return self._mt5

    def _last_error(self) -> Any:
        try:
            return self._module().last_error()
        except Exception:
            return "unavailable"

    def _fail(self, operation: str) -> Mt5ReadError:
        return Mt5ReadError(f"{operation} failed; MT5 last_error={self._last_error()!r}")

    def _account_mode(self, raw_mode: Any) -> AccountTradeMode:
        module = self._module()
        if raw_mode == getattr(module, "ACCOUNT_TRADE_MODE_DEMO", object()):
            return AccountTradeMode.DEMO
        if raw_mode == getattr(module, "ACCOUNT_TRADE_MODE_REAL", object()):
            return AccountTradeMode.REAL
        if raw_mode == getattr(module, "ACCOUNT_TRADE_MODE_CONTEST", object()):
            return AccountTradeMode.CONTEST
        return AccountTradeMode.UNKNOWN

    def _read_account_snapshot(self) -> AccountSnapshot:
        module = self._module()
        terminal = module.terminal_info()
        account = module.account_info()
        connected = (
            terminal is not None
            and bool(_value(terminal, "connected", False))
            and account is not None
        )
        snapshot = AccountSnapshot(
            connected=connected,
            login=_value(account, "login") if account is not None else None,
            server=_value(account, "server") if account is not None else None,
            trade_mode=self._account_mode(
                _value(account, "trade_mode") if account is not None else None
            ),
            trade_allowed=(
                bool(_value(account, "trade_allowed", False)) if account is not None else False
            ),
        )
        # A kill switch blocks execution, not observation. This adapter has no
        # order methods; the separate execution adapter must enforce the full guard.
        read_only_config = replace(self._config, kill_switch_active=False)
        DemoOnlyGuard.validate(read_only_config, snapshot, require_trade_allowed=False)
        return snapshot

    def connect(self) -> AccountSnapshot:
        """Initialize once and verify the configured demo account on every connect call."""
        if self._connected:
            return self._require_connected()
        if self._initialized:
            self.close()

        module = self._module()
        try:
            initialized = (
                module.initialize(path=self._terminal_path)
                if self._terminal_path
                else module.initialize()
            )
        except Exception as exc:
            self._connected = False
            failure = self._fail("initialize")
            try:
                module.shutdown()
            except Exception as shutdown_error:
                self._initialized = True
                raise failure from shutdown_error
            self._initialized = False
            raise failure from exc
        if not initialized:
            self._connected = False
            failure = self._fail("initialize")
            try:
                module.shutdown()
            except Exception as shutdown_error:
                self._initialized = True
                raise failure from shutdown_error
            self._initialized = False
            raise failure

        self._initialized = True
        try:
            snapshot = self._read_account_snapshot()
        except Exception as primary_error:
            self._connected = False
            try:
                module.shutdown()
            except Exception as shutdown_error:
                self._initialized = True
                raise primary_error from shutdown_error
            self._initialized = False
            raise

        self._connected = True
        return snapshot

    def close(self) -> None:
        self._connected = False
        if not self._initialized:
            return
        try:
            self._module().shutdown()
        except Exception as exc:
            # Keep _initialized=True so a later close() can retry cleanup.
            raise self._fail("shutdown") from exc
        self._initialized = False

    def __enter__(self) -> Mt5ReadOnlyClient:
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if exc is None:
            self.close()
            return
        try:
            self.close()
        except Exception as cleanup_error:
            exc.add_note(f"MT5 cleanup also failed: {cleanup_error!r}")

    def _require_connected(self) -> AccountSnapshot:
        if not self._connected:
            raise Mt5Unavailable("MT5 client is not connected")
        # Re-check identity on every public read so a terminal account switch fails closed.
        try:
            return self._read_account_snapshot()
        except Exception:
            self._connected = False
            raise

    def account_snapshot(self) -> AccountSnapshot:
        return self._require_connected()

    def terminal_snapshot(self) -> Mt5TerminalSnapshot:
        """Return non-secret terminal/build/package diagnostics for commissioning."""
        self._require_connected()
        module = self._module()
        raw = module.terminal_info()
        if raw is None:
            raise self._fail("terminal_info")
        version_value: tuple[int, ...] | None = None
        version_reader = getattr(module, "version", None)
        if callable(version_reader):
            try:
                raw_version = version_reader()
                if raw_version is not None:
                    version_value = tuple(int(part) for part in raw_version)
            except (TypeError, ValueError, RuntimeError):
                version_value = None
        raw_build = _value(raw, "build")
        raw_max_bars = _value(raw, "maxbars")
        package_version = getattr(module, "__version__", None)
        return Mt5TerminalSnapshot(
            connected=bool(_value(raw, "connected", False)),
            name=_value(raw, "name"),
            company=_value(raw, "company"),
            path=_value(raw, "path"),
            data_path=_value(raw, "data_path"),
            build=int(raw_build) if raw_build is not None else None,
            max_bars=int(raw_max_bars) if raw_max_bars is not None else None,
            package_version=str(package_version) if package_version is not None else None,
            terminal_version=version_value,
            broker_timezone=self._broker_timezone,
        )

    def account_metrics(self) -> Mt5AccountMetrics:
        """Return current balance/equity/margin metrics from the verified account."""
        self._require_connected()
        raw = self._module().account_info()
        if raw is None:
            raise self._fail("account_info")
        snapshot = self._read_account_snapshot()
        if snapshot.login is None or snapshot.server is None:
            raise Mt5ReadError("verified account identity is incomplete")
        margin_level = _decimal(_value(raw, "margin_level"))
        return Mt5AccountMetrics(
            login=snapshot.login,
            server=snapshot.server,
            currency=str(_value(raw, "currency", "")),
            balance=_required_decimal(_value(raw, "balance"), "balance"),
            equity=_required_decimal(_value(raw, "equity"), "equity"),
            margin=_required_decimal(_value(raw, "margin", 0), "margin"),
            free_margin=_required_decimal(_value(raw, "margin_free"), "margin_free"),
            margin_level=margin_level,
            floating_profit=_required_decimal(_value(raw, "profit", 0), "profit"),
            leverage=int(_value(raw, "leverage", 0)),
            observed_at_utc=datetime.now(UTC),
        )

    def positions(self) -> tuple[Mt5PositionSnapshot, ...]:
        """Read all open positions; no modification or close operation is exposed."""
        self._require_connected()
        try:
            rows = self._module().positions_get()
        except Exception as exc:
            raise self._fail("positions_get") from exc
        if rows is None:
            raise self._fail("positions_get")
        module = self._module()
        output: list[Mt5PositionSnapshot] = []
        for row in rows:
            raw_type = _value(row, "type")
            if raw_type == getattr(module, "POSITION_TYPE_BUY", 0):
                side = "BUY"
            elif raw_type == getattr(module, "POSITION_TYPE_SELL", 1):
                side = "SELL"
            else:
                side = "UNKNOWN"
            epoch_ms = _value(row, "time_msc")
            epoch_seconds = float(epoch_ms) / 1000 if epoch_ms else float(_value(row, "time"))
            opened = broker_epoch_to_utc(epoch_seconds, self._broker_timezone)
            output.append(
                Mt5PositionSnapshot(
                    ticket=int(_value(row, "ticket")),
                    symbol=str(_value(row, "symbol", "")),
                    side=side,
                    volume=_required_decimal(_value(row, "volume"), "position.volume"),
                    price_open=_required_decimal(_value(row, "price_open"), "position.price_open"),
                    price_current=_required_decimal(
                        _value(row, "price_current"), "position.price_current"
                    ),
                    stop_loss=_decimal(_value(row, "sl")),
                    take_profit=_decimal(_value(row, "tp")),
                    profit=_required_decimal(_value(row, "profit", 0), "position.profit"),
                    swap=_required_decimal(_value(row, "swap", 0), "position.swap"),
                    commission=_required_decimal(
                        _value(row, "commission", 0), "position.commission"
                    ),
                    opened_at_utc=opened,
                    magic=int(_value(row, "magic", 0)),
                    comment=str(_value(row, "comment", "")),
                )
            )
        return tuple(sorted(output, key=lambda item: (item.symbol, item.ticket)))

    def orders(self) -> tuple[Mt5OrderSnapshot, ...]:
        """Read all active/pending orders without exposing order mutation methods."""
        self._require_connected()
        try:
            rows = self._module().orders_get()
        except Exception as exc:
            raise self._fail("orders_get") from exc
        if rows is None:
            raise self._fail("orders_get")
        output: list[Mt5OrderSnapshot] = []
        for row in rows:
            epoch_ms = _value(row, "time_setup_msc")
            epoch_seconds = float(epoch_ms) / 1000 if epoch_ms else float(_value(row, "time_setup"))
            setup = broker_epoch_to_utc(epoch_seconds, self._broker_timezone)
            output.append(
                Mt5OrderSnapshot(
                    ticket=int(_value(row, "ticket")),
                    symbol=str(_value(row, "symbol", "")),
                    order_type=int(_value(row, "type", -1)),
                    volume_initial=_required_decimal(
                        _value(row, "volume_initial"), "order.volume_initial"
                    ),
                    volume_current=_required_decimal(
                        _value(row, "volume_current"), "order.volume_current"
                    ),
                    price_open=_required_decimal(_value(row, "price_open"), "order.price_open"),
                    stop_loss=_decimal(_value(row, "sl")),
                    take_profit=_decimal(_value(row, "tp")),
                    setup_at_utc=setup,
                    magic=int(_value(row, "magic", 0)),
                    comment=str(_value(row, "comment", "")),
                )
            )
        return tuple(sorted(output, key=lambda item: (item.symbol, item.ticket)))

    def symbols(self) -> tuple[str, ...]:
        self._require_connected()
        try:
            result = self._module().symbols_get()
        except Exception as exc:
            raise self._fail("symbols_get") from exc
        if result is None:
            raise self._fail("symbols_get")
        return tuple(sorted(str(_value(item, "name")) for item in result))

    def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
        self._require_connected()
        if not symbol.strip():
            raise ValueError("symbol must not be empty")
        try:
            item = self._module().symbol_info(symbol)
        except Exception as exc:
            raise self._fail(f"symbol_info({symbol})") from exc
        if item is None:
            raise self._fail(f"symbol_info({symbol})")
        return BrokerSymbolMetadata(
            symbol=str(_value(item, "name", symbol)),
            description=_value(item, "description"),
            base_currency=_value(item, "currency_base"),
            profit_currency=_value(item, "currency_profit"),
            margin_currency=_value(item, "currency_margin"),
            contract_size=_decimal(_value(item, "trade_contract_size")),
            point=_decimal(_value(item, "point")),
            digits=_value(item, "digits"),
            tick_size=_decimal(_value(item, "trade_tick_size")),
            tick_value=_decimal(_value(item, "trade_tick_value")),
            volume_min=_decimal(_value(item, "volume_min")),
            volume_max=_decimal(_value(item, "volume_max")),
            volume_step=_decimal(_value(item, "volume_step")),
            stops_level_points=_value(item, "trade_stops_level"),
            freeze_level_points=_value(item, "trade_freeze_level"),
            trade_mode=_value(item, "trade_mode"),
        )

    def quote(self, symbol: str) -> MarketQuote:
        self._require_connected()
        if not symbol.strip():
            raise ValueError("symbol must not be empty")
        try:
            tick = self._module().symbol_info_tick(symbol)
        except Exception as exc:
            raise self._fail(f"symbol_info_tick({symbol})") from exc
        if tick is None:
            raise self._fail(f"symbol_info_tick({symbol})")
        time_msc = _value(tick, "time_msc")
        epoch_seconds = float(time_msc) / 1000 if time_msc else float(_value(tick, "time"))
        observed = broker_epoch_to_utc(epoch_seconds, self._broker_timezone)
        return MarketQuote(
            instrument=symbol,
            bid=_required_decimal(_value(tick, "bid"), "bid"),
            ask=_required_decimal(_value(tick, "ask"), "ask"),
            observed_at_utc=observed,
            source="MetaTrader5",
            source_time_epoch_ms=int(time_msc) if time_msc else int(epoch_seconds * 1000),
            broker_timezone=self._broker_timezone,
            broker_time=utc_to_broker_time(observed, self._broker_timezone),
        )

    def _timeframe_constant(self, timeframe: Timeframe) -> int:
        constant_name = _TIMEFRAME_NAMES.get(timeframe)
        if constant_name is None:
            raise ValueError(f"unsupported MT5 timeframe: {timeframe}")
        value = getattr(self._module(), constant_name, None)
        if value is None:
            raise Mt5Unavailable(f"MT5 does not expose {constant_name}")
        return int(value)

    def _normalize_bars(self, symbol: str, timeframe: Timeframe, rows: Any) -> tuple[Mt5Bar, ...]:
        available_at = datetime.now(UTC)
        output: list[Mt5Bar] = []
        for row in rows:
            try:
                source_epoch = int(_value(row, "time"))
                open_time = broker_epoch_to_utc(source_epoch, self._broker_timezone)
                broker_open_time = utc_to_broker_time(open_time, self._broker_timezone)
            except (OverflowError, OSError, TypeError, ValueError) as exc:
                raise Mt5ReadError("MT5 returned an invalid bar timestamp") from exc
            open_price = _required_decimal(_value(row, "open"), "open")
            high = _required_decimal(_value(row, "high"), "high")
            low = _required_decimal(_value(row, "low"), "low")
            close = _required_decimal(_value(row, "close"), "close")
            tick_volume = int(_value(row, "tick_volume", 0))
            spread_points = int(_value(row, "spread", 0))
            real_volume = _required_decimal(_value(row, "real_volume", 0), "real_volume")
            findings = list(
                item.code
                for item in validate_ohlc(open_price=open_price, high=high, low=low, close=close)
            )
            if tick_volume < 0:
                findings.append("NEGATIVE_TICK_VOLUME")
            if spread_points < 0:
                findings.append("NEGATIVE_SPREAD")
            if real_volume < 0:
                findings.append("NEGATIVE_REAL_VOLUME")
            output.append(
                Mt5Bar(
                    instrument=symbol,
                    timeframe=timeframe,
                    open_time_utc=open_time,
                    available_at_utc=available_at,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                    tick_volume=tick_volume,
                    spread_points=spread_points,
                    real_volume=real_volume,
                    quality_flags=tuple(findings),
                    source_time_epoch=source_epoch,
                    broker_open_time=broker_open_time,
                    broker_timezone=self._broker_timezone,
                )
            )
        if any(item.open_time_utc > available_at for item in output):
            raise Mt5ReadError("MT5 returned future-dated bars; refusing point-in-time ingestion")
        output.sort(key=lambda item: item.open_time_utc)
        timestamps = [item.open_time_utc for item in output]
        if len(timestamps) != len(set(timestamps)):
            raise Mt5ReadError("MT5 returned duplicate bar open timestamps")
        return tuple(output)

    def bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        start_utc: datetime,
        end_utc: datetime,
    ) -> tuple[Mt5Bar, ...]:
        self._require_connected()
        if not symbol.strip():
            raise ValueError("symbol must not be empty")
        for name, value in (("start_utc", start_utc), ("end_utc", end_utc)):
            if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
                raise ValueError(f"{name} must be UTC-aware")
        if start_utc >= end_utc:
            raise ValueError("start_utc must be earlier than end_utc")
        try:
            rows = self._module().copy_rates_range(
                symbol,
                self._timeframe_constant(timeframe),
                start_utc.astimezone(UTC),
                end_utc.astimezone(UTC),
            )
        except Exception as exc:
            raise self._fail(f"copy_rates_range({symbol}, {timeframe.value})") from exc
        if rows is None:
            raise self._fail(f"copy_rates_range({symbol}, {timeframe.value})")
        normalized = self._normalize_bars(symbol, timeframe, rows)
        observed_at_utc = datetime.now(UTC)
        closed = (
            bar
            for bar in normalized
            if bar.open_time_utc + _TIMEFRAME_INTERVALS[timeframe] <= observed_at_utc
        )
        return tuple(bar for bar in closed if start_utc <= bar.open_time_utc <= end_utc)

    def available_history(
        self,
        symbol: str,
        timeframe: Timeframe,
        *,
        max_bars: int = 1_000_000,
    ) -> HistoryBatch:
        """Fetch the oldest-to-newest history currently exposed by this MT5 terminal.

        MT5 history is bounded by the terminal's Max. bars in chart setting and by
        max_bars. The returned coverage explicitly reports either limit so callers
        cannot mistake a truncated sample for complete broker history.
        """
        self._require_connected()
        if not symbol.strip():
            raise ValueError("symbol must not be empty")
        if not 1 <= max_bars <= _MAX_HISTORY_BARS:
            raise ValueError(f"max_bars must be between 1 and {_MAX_HISTORY_BARS}")
        module = self._module()
        terminal = module.terminal_info()
        raw_terminal_limit = _value(terminal, "maxbars") if terminal is not None else None
        terminal_limit = (
            int(raw_terminal_limit)
            if raw_terminal_limit is not None and int(raw_terminal_limit) > 0
            else None
        )
        try:
            # MT5 defines bar index 0 as the current forming candle and index 1
            # as the most recent completed candle. Start at 1 so the requested
            # count is a count of closed bars, not closed bars plus one live bar.
            rows = module.copy_rates_from_pos(
                symbol, self._timeframe_constant(timeframe), 1, max_bars
            )
        except Exception as exc:
            raise self._fail(f"copy_rates_from_pos({symbol}, {timeframe.value})") from exc
        if rows is None:
            raise self._fail(f"copy_rates_from_pos({symbol}, {timeframe.value})")
        normalized = self._normalize_bars(symbol, timeframe, rows)
        # Defend against a stale/inconsistent terminal response even though
        # start_pos=1 should return completed bars only.
        as_of_utc = datetime.now(UTC)
        closed_bars = tuple(
            bar
            for bar in normalized
            if bar.open_time_utc + _TIMEFRAME_INTERVALS[timeframe] <= as_of_utc
        )
        terminal_closed_limit = max(0, terminal_limit - 1) if terminal_limit else None
        effective_limit = (
            min(max_bars, terminal_closed_limit)
            if terminal_closed_limit is not None
            else max_bars
        )
        return HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=closed_bars,
            requested_max_bars=max_bars,
            terminal_max_bars=terminal_limit,
            limit_reached=len(normalized) >= effective_limit,
        )
