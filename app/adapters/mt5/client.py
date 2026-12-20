"""Read-only MetaTrader 5 terminal adapter.

The vendor package is imported lazily so the application and its CI suite remain
usable on non-Windows hosts. This module deliberately exposes no order methods.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from importlib import import_module
from typing import Any, Mapping

from app.core.safety import AccountSnapshot, DemoOnlyConfig, DemoOnlyGuard
from app.data.quality import validate_ohlc
from app.domain.contracts import MarketQuote
from app.domain.enums import AccountTradeMode, Timeframe


class Mt5Unavailable(RuntimeError):
    """The MetaTrader5 Python package or terminal is unavailable."""


class Mt5ReadError(RuntimeError):
    """A read-only terminal operation failed."""


def _value(record: object, key: str, default: Any = None) -> Any:
    if isinstance(record, Mapping):
        return record.get(key, default)
    return getattr(record, key, default)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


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


class Mt5ReadOnlyClient:
    """Small, injectable adapter that can only inspect a positively identified demo terminal."""

    def __init__(
        self,
        config: DemoOnlyConfig,
        *,
        mt5_module: Any | None = None,
        terminal_path: str | None = None,
    ) -> None:
        self._config = config
        self._mt5 = mt5_module
        self._terminal_path = terminal_path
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
            trade_mode=self._account_mode(_value(account, "trade_mode") if account is not None else None),
        )
        DemoOnlyGuard.validate(self._config, snapshot)
        return snapshot

    def connect(self) -> AccountSnapshot:
        """Initialize the terminal and fail closed unless the exact configured demo account matches."""
        module = self._module()
        initialized = (
            module.initialize(path=self._terminal_path)
            if self._terminal_path
            else module.initialize()
        )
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
        result = self._module().symbols_get()
        if result is None:
            raise self._fail("symbols_get")
        return tuple(sorted(str(_value(item, "name")) for item in result))

    def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
        self._require_connected()
        item = self._module().symbol_info(symbol)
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
        tick = self._module().symbol_info_tick(symbol)
        if tick is None:
            raise self._fail(f"symbol_info_tick({symbol})")
        time_msc = _value(tick, "time_msc")
        epoch_seconds = float(time_msc) / 1000 if time_msc else float(_value(tick, "time"))
        observed = datetime.fromtimestamp(epoch_seconds, tz=timezone.utc)
        return MarketQuote(
            instrument=symbol,
            bid=Decimal(str(_value(tick, "bid"))),
            ask=Decimal(str(_value(tick, "ask"))),
            observed_at_utc=observed,
            source="MetaTrader5",
        )

    def bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        start_utc: datetime,
        end_utc: datetime,
    ) -> tuple[Mt5Bar, ...]:
        self._require_connected()
        for name, value in (("start_utc", start_utc), ("end_utc", end_utc)):
            if value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(value):
                raise ValueError(f"{name} must be UTC-aware")
        if start_utc >= end_utc:
            raise ValueError("start_utc must be earlier than end_utc")
        constant_name = _TIMEFRAME_NAMES[timeframe]
        timeframe_constant = getattr(self._module(), constant_name, None)
        if timeframe_constant is None:
            raise Mt5Unavailable(f"MT5 does not expose {constant_name}")
        rows = self._module().copy_rates_range(
            symbol, timeframe_constant, start_utc, end_utc
        )
        if rows is None:
            raise self._fail(f"copy_rates_range({symbol}, {timeframe.value})")
        available_at = datetime.now(timezone.utc)
        output: list[Mt5Bar] = []
        for row in rows:
            open_time = datetime.fromtimestamp(int(_value(row, "time")), tz=timezone.utc)
            open_price = Decimal(str(_value(row, "open")))
            high = Decimal(str(_value(row, "high")))
            low = Decimal(str(_value(row, "low")))
            close = Decimal(str(_value(row, "close")))
            findings = validate_ohlc(
                open_price=open_price, high=high, low=low, close=close
            )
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
                    tick_volume=int(_value(row, "tick_volume", 0)),
                    spread_points=int(_value(row, "spread", 0)),
                    real_volume=Decimal(str(_value(row, "real_volume", 0))),
                    quality_flags=tuple(item.code for item in findings),
                )
            )
        return tuple(output)
