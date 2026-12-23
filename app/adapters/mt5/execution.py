"""Demo-only MetaTrader 5 market-order adapter used exclusively by Agent 7."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from importlib import import_module
from typing import Any

from app.core.safety import AccountSnapshot, DemoOnlyConfig, DemoOnlyGuard
from app.domain.contracts import TradeDecision
from app.domain.enums import AccountTradeMode, DecisionAction
from app.services.broker_time import DEFAULT_BROKER_TIMEZONE, broker_epoch_to_utc


class Mt5ExecutionError(RuntimeError):
    """An order could not safely be submitted."""


class Mt5OrderRejected(Mt5ExecutionError):
    """A preflight check or explicit broker response rejected the order."""


class Mt5ExecutionUnknown(Mt5ExecutionError):
    """The order_send outcome is ambiguous; automatic retry is prohibited."""


def _value(record: object, key: str, default: Any = None) -> Any:
    if isinstance(record, Mapping):
        return record.get(key, default)
    field_names = getattr(getattr(record, "dtype", None), "names", None)
    if field_names is not None and key in field_names:
        return record[key]  # type: ignore[index]
    return getattr(record, key, default)


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise Mt5OrderRejected(f"MT5 returned invalid {field}") from exc
    if not result.is_finite():
        raise Mt5OrderRejected(f"MT5 returned non-finite {field}")
    return result


def _utc(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() == UTC.utcoffset(value)


@dataclass(frozen=True, slots=True)
class Mt5ExecutionResult:
    status: str
    retcode: int
    order_ticket: int | None
    deal_ticket: int | None
    position_ticket: int | None
    volume_filled: Decimal
    price_filled: Decimal
    comment: str
    protection_verified: bool


class Mt5ExecutionClient:
    """One-shot demo market-order sender with preflight and SL/TP verification.

    This adapter intentionally has no retry, modify, close, or live-account path.
    """

    def __init__(
        self,
        config: DemoOnlyConfig,
        *,
        mt5_module: Any | None = None,
        terminal_path: str | None = None,
        broker_timezone: str = DEFAULT_BROKER_TIMEZONE,
        magic_number: int = 708001,
        deviation_points: int = 20,
        max_quote_age_seconds: int = 5,
        max_entry_deviation_ticks: Decimal = Decimal("2"),
    ) -> None:
        if magic_number <= 0 or deviation_points < 0 or max_quote_age_seconds <= 0:
            raise ValueError("invalid MT5 execution client settings")
        if not max_entry_deviation_ticks.is_finite() or max_entry_deviation_ticks <= 0:
            raise ValueError("max_entry_deviation_ticks must be finite and positive")
        self._config = config
        self._mt5 = mt5_module
        self._terminal_path = terminal_path
        self._broker_timezone = broker_timezone
        self._magic = magic_number
        self._deviation = deviation_points
        self._max_quote_age = max_quote_age_seconds
        self._max_entry_deviation_ticks = max_entry_deviation_ticks
        self._connected = False

    def _module(self) -> Any:
        if self._mt5 is None:
            try:
                self._mt5 = import_module("MetaTrader5")
            except ImportError as exc:
                raise Mt5ExecutionError(
                    "MetaTrader5 package is unavailable on this Windows PC"
                ) from exc
        return self._mt5

    def _snapshot(self) -> AccountSnapshot:
        module = self._module()
        terminal = module.terminal_info()
        raw = module.account_info()
        connected = (
            terminal is not None
            and bool(_value(terminal, "connected", False))
            and raw is not None
        )
        mode_value = _value(raw, "trade_mode") if raw is not None else None
        if mode_value == getattr(module, "ACCOUNT_TRADE_MODE_DEMO", object()):
            mode = AccountTradeMode.DEMO
        elif mode_value == getattr(module, "ACCOUNT_TRADE_MODE_REAL", object()):
            mode = AccountTradeMode.REAL
        elif mode_value == getattr(module, "ACCOUNT_TRADE_MODE_CONTEST", object()):
            mode = AccountTradeMode.CONTEST
        else:
            mode = AccountTradeMode.UNKNOWN
        return AccountSnapshot(
            connected=connected,
            login=_value(raw, "login") if raw is not None else None,
            server=_value(raw, "server") if raw is not None else None,
            trade_mode=mode,
        )

    def connect(self) -> AccountSnapshot:
        module = self._module()
        try:
            initialized = (
                module.initialize(path=self._terminal_path)
                if self._terminal_path
                else module.initialize()
            )
        except Exception as exc:
            raise Mt5ExecutionError("MT5 terminal initialization failed") from exc
        if not initialized:
            raise Mt5ExecutionError(f"MT5 initialize failed: {module.last_error()!r}")
        try:
            snapshot = self._snapshot()
            DemoOnlyGuard.validate(self._config, snapshot)
        except Exception:
            module.shutdown()
            raise
        self._connected = True
        return snapshot

    def close(self) -> None:
        if self._connected:
            self._module().shutdown()
            self._connected = False

    def account_snapshot(self) -> AccountSnapshot:
        if not self._connected:
            raise Mt5ExecutionError("MT5 execution client is not connected")
        snapshot = self._snapshot()
        DemoOnlyGuard.validate(self._config, snapshot)
        return snapshot

    def _filling_type(self, symbol_info: object) -> int:
        module = self._module()
        flags = int(_value(symbol_info, "filling_mode", 0))
        fok_flag = int(getattr(module, "SYMBOL_FILLING_FOK", 1))
        ioc_flag = int(getattr(module, "SYMBOL_FILLING_IOC", 2))
        if flags & fok_flag:
            return int(getattr(module, "ORDER_FILLING_FOK"))
        if flags & ioc_flag:
            return int(getattr(module, "ORDER_FILLING_IOC"))
        return int(getattr(module, "ORDER_FILLING_RETURN"))

    def _verify_protection(
        self,
        *,
        symbol: str,
        position_ticket: int | None,
        magic: int,
        comment: str,
        stop_loss: Decimal,
        take_profit: Decimal,
        tick_size: Decimal,
    ) -> bool:
        try:
            rows = (
                self._module().positions_get(ticket=position_ticket)
                if position_ticket
                else module.positions_get(symbol=symbol)
            )
        except Exception:
            return False
        if rows is None:
            return False
        for row in rows:
            if position_ticket and int(_value(row, "ticket", 0)) != position_ticket:
                continue
            if int(_value(row, "magic", 0)) != magic:
                continue
            if str(_value(row, "comment", "")) != comment:
                continue
            raw_sl = _value(row, "sl")
            raw_tp = _value(row, "tp")
            if raw_sl in (None, 0, 0.0) or raw_tp in (None, 0, 0.0):
                return False
            try:
                actual_sl = _decimal(raw_sl, "position.sl")
                actual_tp = _decimal(raw_tp, "position.tp")
            except Mt5OrderRejected:
                return False
            tolerance = tick_size / Decimal("2")
            return (
                abs(actual_sl - stop_loss) <= tolerance
                and abs(actual_tp - take_profit) <= tolerance
            )
        return False

    def submit_market_order(
        self,
        proposal: TradeDecision,
        *,
        volume: Decimal,
        now_utc: datetime,
        idempotency_key: str,
    ) -> Mt5ExecutionResult:
        """Submit exactly once after validating account, quote, contract and protection."""
        self.account_snapshot()
        if not _utc(now_utc):
            raise ValueError("now_utc must be UTC-aware")
        if proposal.action not in (DecisionAction.BUY, DecisionAction.SELL):
            raise Mt5OrderRejected("only BUY or SELL proposals can be executed")
        if (
            proposal.entry_price is None
            or proposal.stop_loss is None
            or proposal.take_profit is None
            or proposal.expires_at_utc is None
        ):
            raise Mt5OrderRejected("proposal is missing required price levels or expiry")
        if proposal.expires_at_utc <= now_utc:
            raise Mt5OrderRejected("proposal has expired")
        if not volume.is_finite() or volume <= 0:
            raise Mt5OrderRejected("approved volume must be finite and positive")
        if not idempotency_key.strip():
            raise ValueError("idempotency_key must not be empty")

        module = self._module()
        symbol = proposal.instrument or ""
        if not symbol:
            raise Mt5OrderRejected("proposal instrument is missing")
        try:
            symbol_info = module.symbol_info(symbol)
            tick = module.symbol_info_tick(symbol)
        except Exception as exc:
            raise Mt5OrderRejected("MT5 symbol or quote lookup failed") from exc
        if symbol_info is None or tick is None:
            raise Mt5OrderRejected("MT5 symbol metadata or quote is unavailable")

        trade_mode = int(_value(symbol_info, "trade_mode", -1))
        full_mode = int(getattr(module, "SYMBOL_TRADE_MODE_FULL", 4))
        long_mode = int(getattr(module, "SYMBOL_TRADE_MODE_LONGONLY", 1))
        short_mode = int(getattr(module, "SYMBOL_TRADE_MODE_SHORTONLY", 2))
        permitted_modes = (
            (full_mode, long_mode)
            if proposal.action is DecisionAction.BUY
            else (full_mode, short_mode)
        )
        if trade_mode not in permitted_modes:
            raise Mt5OrderRejected("broker symbol trade mode does not permit this side")

        tick_size = _decimal(_value(symbol_info, "trade_tick_size"), "trade_tick_size")
        point = _decimal(_value(symbol_info, "point"), "point")
        volume_min = _decimal(_value(symbol_info, "volume_min"), "volume_min")
        volume_max = _decimal(_value(symbol_info, "volume_max"), "volume_max")
        volume_step = _decimal(_value(symbol_info, "volume_step"), "volume_step")
        if min(tick_size, point, volume_min, volume_max, volume_step) <= 0:
            raise Mt5OrderRejected("broker symbol metadata contains non-positive limits")
        if volume < volume_min or volume > volume_max or volume % volume_step != 0:
            raise Mt5OrderRejected("approved volume violates broker volume limits")

        time_msc = _value(tick, "time_msc")
        epoch_seconds = (
            float(time_msc) / 1000 if time_msc else float(_value(tick, "time"))
        )
        observed_at = broker_epoch_to_utc(epoch_seconds, self._broker_timezone)
        if proposal.data_as_of_utc is not None and observed_at < proposal.data_as_of_utc:
            raise Mt5OrderRejected("MT5 quote predates proposal data timestamp")
        if observed_at > now_utc or now_utc - observed_at > timedelta(
            seconds=self._max_quote_age
        ):
            raise Mt5OrderRejected("MT5 quote is stale or future-dated")
        bid = _decimal(_value(tick, "bid"), "bid")
        ask = _decimal(_value(tick, "ask"), "ask")
        if bid <= 0 or ask < bid:
            raise Mt5OrderRejected("MT5 quote is invalid")
        expected_entry = ask if proposal.action is DecisionAction.BUY else bid
        if abs(proposal.entry_price - expected_entry) > (
            tick_size * self._max_entry_deviation_ticks
        ):
            raise Mt5OrderRejected("market price moved beyond proposal tolerance")

        if proposal.action is DecisionAction.BUY:
            if not (proposal.stop_loss < bid and proposal.take_profit > ask):
                raise Mt5OrderRejected("BUY protection levels are on the wrong side of market")
            order_type = int(getattr(module, "ORDER_TYPE_BUY"))
        else:
            if not (proposal.stop_loss > ask and proposal.take_profit < bid):
                raise Mt5OrderRejected("SELL protection levels are on the wrong side of market")
            order_type = int(getattr(module, "ORDER_TYPE_SELL"))
        if not all(
            (price / tick_size) == (price / tick_size).to_integral_value()
            for price in (proposal.entry_price, proposal.stop_loss, proposal.take_profit)
        ):
            raise Mt5OrderRejected("SL/TP prices are not aligned to broker tick size")
        stops_level = int(_value(symbol_info, "trade_stops_level", 0))
        minimum_stop_distance = point * Decimal(stops_level)
        if min(
            abs(expected_entry - proposal.stop_loss),
            abs(proposal.take_profit - expected_entry),
        ) < minimum_stop_distance:
            raise Mt5OrderRejected("SL/TP is closer than broker minimum distance")

        comment = f"AITS-{idempotency_key[:20]}"
        request = {
            "action": int(getattr(module, "TRADE_ACTION_DEAL")),
            "symbol": symbol,
            "volume": float(volume),
            "type": order_type,
            "price": float(expected_entry),
            "sl": float(proposal.stop_loss),
            "tp": float(proposal.take_profit),
            "deviation": self._deviation,
            "magic": self._magic,
            "comment": comment,
            "type_time": int(getattr(module, "ORDER_TIME_GTC")),
            "type_filling": self._filling_type(symbol_info),
        }
        try:
            check = module.order_check(request)
        except Exception as exc:
            raise Mt5OrderRejected("MT5 order_check call failed") from exc
        if check is None:
            raise Mt5OrderRejected("MT5 order_check returned no result")
        check_retcode = int(_value(check, "retcode", -1))
        done_retcode = int(getattr(module, "TRADE_RETCODE_DONE", 10009))
        if check_retcode not in (0, done_retcode):
            raise Mt5OrderRejected(
                f"MT5 order_check rejected request with retcode {check_retcode}"
            )

        try:
            result = module.order_send(request)
        except Exception as exc:
            raise Mt5ExecutionUnknown(
                "order_send raised after submission attempt; reconcile before retry"
            ) from exc
        if result is None:
            raise Mt5ExecutionUnknown(
                "order_send returned no result; reconcile before retry"
            )
        retcode = int(_value(result, "retcode", -1))
        partial_retcode = int(getattr(module, "TRADE_RETCODE_DONE_PARTIAL", 10010))
        placed_retcode = int(getattr(module, "TRADE_RETCODE_PLACED", 10008))
        if retcode not in (done_retcode, partial_retcode, placed_retcode):
            raise Mt5OrderRejected(f"broker rejected order with retcode {retcode}")

        position_ticket_raw = _value(result, "position")
        position_ticket = (
            int(position_ticket_raw) if position_ticket_raw not in (None, 0) else None
        )
        protection_verified = self._verify_protection(
            symbol=symbol,
            position_ticket=position_ticket,
            magic=self._magic,
            comment=comment,
            stop_loss=proposal.stop_loss,
            take_profit=proposal.take_profit,
            tick_size=tick_size,
        )
        status = (
            "PARTIAL"
            if retcode == partial_retcode
            else "PLACED"
            if retcode == placed_retcode
            else "FILLED"
        )
        volume_filled = _decimal(_value(result, "volume", 0), "result.volume")
        price_filled = _decimal(_value(result, "price", 0), "result.price")
        order_raw = _value(result, "order")
        deal_raw = _value(result, "deal")
        return Mt5ExecutionResult(
            status=status,
            retcode=retcode,
            order_ticket=int(order_raw) if order_raw not in (None, 0) else None,
            deal_ticket=int(deal_raw) if deal_raw not in (None, 0) else None,
            position_ticket=position_ticket,
            volume_filled=volume_filled,
            price_filled=price_filled,
            comment=str(_value(result, "comment", "")),
            protection_verified=protection_verified,
        )
