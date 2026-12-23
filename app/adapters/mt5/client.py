"""Read-only MetaTrader 5 terminal adapter.

The vendor package is imported lazily so CI and non-Windows development do not
require MetaTrader 5. This module deliberately exposes no order methods.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from importlib import import_module
from typing import Any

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
        self._broker_timezone = broker_timezone
        self._connected = False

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
        )
        # A kill switch blocks execution, not observation. This adapter has no
        # order methods; the separate execution adapter must enforce the full guard.
        read_only_config = replace(self._config, kill_switch_active=False)
        DemoOnlyGuard.validate(read_only_config, snapshot)
        return snapshot

    def connect(self) -> AccountSnapshot:
        """Initialize and verify the configured demo account."""
        module = self._module()
        try:
            initialized = (
                module.initialize(path=self._terminal_path)
                if self._terminal_path
                else module.initialize()
            )
        except Exception as exc:
            raise self._fail("initialize") from exc
        if not initialized:
            raise self._fail("initialize")
        try:
            snapshot = self._read_account_snapshot()
        except Exception:
            module.shutdown()
            raise
        self._connected = True
        return snapshot

    def close(self) -> None:
        if self._connected:
            self._module().shutdown()
            self._connected = False

    def __enter__(self) -> Mt5ReadOnlyClient:
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _require_connected(self) -> None:
        if not self._connected:
            raise Mt5Unavailable("MT5 client is not connected")
        # Re-check identity on every public read so a terminal account switch fails closed.
        self._read_account_snapshot()

    def account_snapshot(self) -> AccountSnapshot:
        self._require_connected()
        return self._read_account_snapshot()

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
            broker_start = utc_to_broker_time(start_utc, self._broker_timezone).replace(tzinfo=UTC)
            broker_end = utc_to_broker_time(end_utc, self._broker_timezone).replace(tzinfo=UTC)
            rows = self._module().copy_rates_range(
                symbol, self._timeframe_constant(timeframe), broker_start, broker_end
            )
        except Exception as exc:
            raise self._fail(f"copy_rates_range({symbol}, {timeframe.value})") from exc
        if rows is None:
            raise self._fail(f"copy_rates_range({symbol}, {timeframe.value})")
        normalized = self._normalize_bars(symbol, timeframe, rows)
        return tuple(bar for bar in normalized if start_utc <= bar.open_time_utc <= end_utc)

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
            rows = module.copy_rates_from_pos(
                symbol, self._timeframe_constant(timeframe), 0, max_bars
            )
        except Exception as exc:
            raise self._fail(f"copy_rates_from_pos({symbol}, {timeframe.value})") from exc
        if rows is None:
            raise self._fail(f"copy_rates_from_pos({symbol}, {timeframe.value})")
        normalized = self._normalize_bars(symbol, timeframe, rows)
        effective_limit = min(max_bars, terminal_limit) if terminal_limit else max_bars
        return HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=normalized,
            requested_max_bars=max_bars,
            terminal_max_bars=terminal_limit,
            limit_reached=len(normalized) >= effective_limit,
        )
