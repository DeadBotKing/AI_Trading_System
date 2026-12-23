"""Cost-aware, conservative OHLC trade simulator for Agent 10 walk-forward scoring."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.agents.agent_10_testing_evaluation.walk_forward import BarObservation


class SimulationInputError(ValueError):
    """A simulated order or market observation is invalid."""


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise SimulationInputError(f"{field} must be a decimal number") from exc
    if not result.is_finite():
        raise SimulationInputError(f"{field} must be finite")
    return result


def _utc(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() == UTC.utcoffset(value)


@dataclass(frozen=True, slots=True)
class ExecutionCostModel:
    """Broker-specific simulation assumptions; all monetary values use account currency."""

    tick_size: Decimal
    tick_value_per_lot: Decimal
    point_size: Decimal
    commission_per_lot_round_turn: Decimal
    slippage_points_per_side: Decimal
    margin_per_lot: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    max_spread_points: int
    default_spread_points: int
    max_entry_deviation_ticks: Decimal
    max_risk_per_trade_fraction: Decimal = Decimal("0.0025")
    max_margin_usage_fraction: Decimal = Decimal("0.8")
    stops_level_points: int = 0
    swap_per_lot_per_bar: Decimal = Decimal("0")
    max_holding_bars: int = 24
    minimum_closed_trades: int = 30
    minimum_profit_factor: Decimal = Decimal("1")
    maximum_drawdown_fraction: Decimal = Decimal("0.2")

    def __post_init__(self) -> None:
        for name in (
            "tick_size",
            "tick_value_per_lot",
            "point_size",
            "margin_per_lot",
            "volume_min",
            "volume_max",
            "volume_step",
            "max_entry_deviation_ticks",
        ):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{name} must be a finite positive Decimal")
        for name in ("commission_per_lot_round_turn", "slippage_points_per_side"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite non-negative Decimal")
        if not self.swap_per_lot_per_bar.is_finite():
            raise ValueError("swap_per_lot_per_bar must be finite")
        if self.volume_min > self.volume_max:
            raise ValueError("volume_min must not exceed volume_max")
        if self.max_spread_points < 0 or self.default_spread_points < 0:
            raise ValueError("spread limits must not be negative")
        if self.stops_level_points < 0 or self.max_holding_bars < 1:
            raise ValueError("stop distance and holding period are invalid")
        if self.minimum_closed_trades < 1:
            raise ValueError("minimum_closed_trades must be positive")
        if not Decimal("0") < self.max_risk_per_trade_fraction <= Decimal("1"):
            raise ValueError("max_risk_per_trade_fraction must be in (0, 1]")
        if not Decimal("0") < self.max_margin_usage_fraction <= Decimal("1"):
            raise ValueError("max_margin_usage_fraction must be in (0, 1]")
        if not Decimal("0") < self.maximum_drawdown_fraction <= Decimal("1"):
            raise ValueError("maximum_drawdown_fraction must be in (0, 1]")
        if not self.minimum_profit_factor.is_finite() or self.minimum_profit_factor < 0:
            raise ValueError("minimum_profit_factor must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class ClosedSimulatedTrade:
    side: str
    volume: Decimal
    opened_at_utc: datetime
    closed_at_utc: datetime
    entry_reference_price: Decimal
    exit_reference_price: Decimal
    gross_pnl: Decimal
    slippage_cost: Decimal
    commission: Decimal
    swap: Decimal
    net_pnl: Decimal
    exit_reason: str


@dataclass(slots=True)
class _OpenPosition:
    side: str
    volume: Decimal
    opened_at_utc: datetime
    entry_reference_price: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    bars_held: int = 0
    accumulated_swap: Decimal = Decimal("0")
    entry_slippage_cost: Decimal = Decimal("0")


class BarExecutionSimulator:
    """Single-position, one-symbol simulator with conservative intrabar resolution.

    OHLC values are treated as bid prices. BUY entries pay spread; SELL exits pay
    spread. If stop and target are both touched in one bar, stop loss wins.
    """

    def __init__(
        self,
        *,
        instrument: str,
        timeframe: str,
        initial_balance: Decimal,
        cost_model: ExecutionCostModel,
    ) -> None:
        if not instrument.strip() or not timeframe.strip():
            raise ValueError("instrument and timeframe are required")
        if not initial_balance.is_finite() or initial_balance <= 0:
            raise ValueError("initial_balance must be finite and positive")
        self.instrument = instrument
        self.timeframe = timeframe
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.cost_model = cost_model
        self._position: _OpenPosition | None = None
        self._closed: list[ClosedSimulatedTrade] = []
        self._rejected = 0
        self._last_bar_time: datetime | None = None
        self._equity_curve: list[Decimal] = [initial_balance]
        self._peak_equity = initial_balance
        self._max_drawdown = Decimal("0")
        self._finalized = False

    def __call__(self, prediction: Mapping[str, Any], actual: BarObservation) -> dict[str, Any]:
        if self._finalized:
            raise SimulationInputError("simulator is already finalized")
        self._validate_bar(actual)
        self._last_bar_time = actual.event_time_utc

        if self._position is not None:
            return self._advance_position(actual)

        action = str(prediction.get("action", "NO_TRADE")).upper()
        if action in {"NO_TRADE", "HOLD", "NONE"}:
            self._record_equity(actual)
            return {"passed": True, "action": "NO_TRADE", "trade_closed": False}
        if action not in {"BUY", "SELL"}:
            return self._reject(actual, "unsupported_action")

        try:
            self._open_from_prediction(action, prediction, actual)
        except SimulationInputError as exc:
            return self._reject(actual, str(exc))
        return self._advance_position(actual)

    def _validate_bar(self, bar: BarObservation) -> None:
        if bar.instrument != self.instrument or bar.timeframe != self.timeframe:
            raise SimulationInputError("bar instrument/timeframe differs from simulator scope")
        if self._last_bar_time is not None and bar.event_time_utc <= self._last_bar_time:
            raise SimulationInputError("simulation bars must be strictly chronological")

    def _spread_points(self, bar: BarObservation) -> int:
        return (
            bar.spread_points
            if bar.spread_points is not None
            else self.cost_model.default_spread_points
        )

    def _open_from_prediction(
        self, action: str, prediction: Mapping[str, Any], bar: BarObservation
    ) -> None:
        model = self.cost_model
        volume = _decimal(prediction.get("volume"), "volume")
        entry = _decimal(prediction.get("entry_price"), "entry_price")
        stop = _decimal(prediction.get("stop_loss"), "stop_loss")
        target = _decimal(prediction.get("take_profit"), "take_profit")
        expiry = prediction.get("expires_at_utc")
        if isinstance(expiry, str):
            try:
                expiry = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            except ValueError as exc:
                raise SimulationInputError("expires_at_utc is invalid") from exc
        if not isinstance(expiry, datetime) or not _utc(expiry):
            raise SimulationInputError("expires_at_utc must be a UTC timestamp")
        if bar.event_time_utc > expiry:
            raise SimulationInputError("proposal_expired")
        if volume < model.volume_min or volume > model.volume_max:
            raise SimulationInputError("volume_outside_broker_limits")
        if volume % model.volume_step != 0:
            raise SimulationInputError("volume_not_aligned_to_broker_step")

        spread_points = self._spread_points(bar)
        if spread_points > model.max_spread_points:
            raise SimulationInputError("spread_limit_exceeded")
        spread = Decimal(spread_points) * model.point_size
        entry_reference = bar.open + spread if action == "BUY" else bar.open
        if abs(entry - entry_reference) > model.max_entry_deviation_ticks * model.tick_size:
            raise SimulationInputError("entry_price_deviation_exceeded")
        for price in (entry_reference, stop, target):
            units = price / model.tick_size
            if units != units.to_integral_value():
                raise SimulationInputError("price_not_aligned_to_tick_size")
        if action == "BUY":
            if not stop < entry_reference < target:
                raise SimulationInputError("buy_levels_on_wrong_side")
        elif not target < entry_reference < stop:
            raise SimulationInputError("sell_levels_on_wrong_side")
        minimum_distance = Decimal(model.stops_level_points) * model.point_size
        if min(abs(entry_reference - stop), abs(target - entry_reference)) < minimum_distance:
            raise SimulationInputError("broker_minimum_stop_distance_not_met")

        slippage_price = model.slippage_points_per_side * model.point_size
        stop_distance_ticks = abs(entry_reference - stop) / model.tick_size
        stop_risk = stop_distance_ticks * model.tick_value_per_lot * volume
        slippage_risk = (
            Decimal("2") * slippage_price / model.tick_size * model.tick_value_per_lot * volume
        )
        commission = model.commission_per_lot_round_turn * volume
        if stop_risk + slippage_risk + commission > (
            self.balance * model.max_risk_per_trade_fraction
        ):
            raise SimulationInputError("trade_risk_budget_exceeded")
        if model.margin_per_lot * volume > (self.balance * model.max_margin_usage_fraction):
            raise SimulationInputError("margin_budget_exceeded")

        entry_slippage = slippage_price / model.tick_size * model.tick_value_per_lot * volume
        self._position = _OpenPosition(
            side=action,
            volume=volume,
            opened_at_utc=bar.event_time_utc,
            entry_reference_price=entry_reference,
            stop_loss=stop,
            take_profit=target,
            entry_slippage_cost=entry_slippage,
        )

    def _advance_position(self, bar: BarObservation) -> dict[str, Any]:
        position = self._position
        if position is None:
            raise RuntimeError("no open position to advance")
        model = self.cost_model
        spread = Decimal(self._spread_points(bar)) * model.point_size
        position.bars_held += 1
        position.accumulated_swap += model.swap_per_lot_per_bar * position.volume

        if position.side == "BUY":
            stop_hit = bar.low <= position.stop_loss
            target_hit = bar.high >= position.take_profit
            if stop_hit:
                exit_reference = min(position.stop_loss, bar.open)
                reason = "STOP_LOSS"
            elif target_hit:
                exit_reference = position.take_profit
                reason = "TAKE_PROFIT"
            elif position.bars_held >= model.max_holding_bars:
                exit_reference = bar.close
                reason = "TIME_EXIT"
            else:
                self._record_equity(bar)
                return {"passed": True, "action": "BUY", "trade_closed": False}
        else:
            ask_low = bar.low + spread
            ask_high = bar.high + spread
            stop_hit = ask_high >= position.stop_loss
            target_hit = ask_low <= position.take_profit
            if stop_hit:
                exit_reference = max(position.stop_loss, bar.open + spread)
                reason = "STOP_LOSS"
            elif target_hit:
                exit_reference = position.take_profit
                reason = "TAKE_PROFIT"
            elif position.bars_held >= model.max_holding_bars:
                exit_reference = bar.close + spread
                reason = "TIME_EXIT"
            else:
                self._record_equity(bar)
                return {"passed": True, "action": "SELL", "trade_closed": False}

        return self._close_position(bar, exit_reference, reason)

    def _close_position(
        self, bar: BarObservation, exit_reference: Decimal, reason: str
    ) -> dict[str, Any]:
        position = self._position
        if position is None:
            raise RuntimeError("no open position to close")
        model = self.cost_model
        exit_slippage = (
            model.slippage_points_per_side
            * model.point_size
            / model.tick_size
            * model.tick_value_per_lot
            * position.volume
        )
        if position.side == "BUY":
            gross = (
                (exit_reference - position.entry_reference_price)
                / model.tick_size
                * model.tick_value_per_lot
                * position.volume
            )
        else:
            gross = (
                (position.entry_reference_price - exit_reference)
                / model.tick_size
                * model.tick_value_per_lot
                * position.volume
            )
        slippage = position.entry_slippage_cost + exit_slippage
        commission = model.commission_per_lot_round_turn * position.volume
        net = gross - slippage - commission + position.accumulated_swap
        self.balance += net
        self._closed.append(
            ClosedSimulatedTrade(
                side=position.side,
                volume=position.volume,
                opened_at_utc=position.opened_at_utc,
                closed_at_utc=bar.event_time_utc,
                entry_reference_price=position.entry_reference_price,
                exit_reference_price=exit_reference,
                gross_pnl=gross,
                slippage_cost=slippage,
                commission=commission,
                swap=position.accumulated_swap,
                net_pnl=net,
                exit_reason=reason,
            )
        )
        self._position = None
        self._record_equity(bar)
        return {
            "passed": True,
            "action": position.side,
            "trade_closed": True,
            "net_pnl": str(net),
            "exit_reason": reason,
        }

    def _reject(self, bar: BarObservation, reason: str) -> dict[str, Any]:
        self._rejected += 1
        self._record_equity(bar)
        return {
            "passed": False,
            "action": "REJECTED",
            "trade_closed": False,
            "reject_reason": reason,
        }

    def _record_equity(self, bar: BarObservation) -> None:
        equity = self.balance
        position = self._position
        if position is not None:
            model = self.cost_model
            spread = Decimal(self._spread_points(bar)) * model.point_size
            exit_reference = bar.close if position.side == "BUY" else bar.close + spread
            if position.side == "BUY":
                unrealized = (
                    (exit_reference - position.entry_reference_price)
                    / model.tick_size
                    * model.tick_value_per_lot
                    * position.volume
                )
            else:
                unrealized = (
                    (position.entry_reference_price - exit_reference)
                    / model.tick_size
                    * model.tick_value_per_lot
                    * position.volume
                )
            estimated_exit_slippage = (
                model.slippage_points_per_side
                * model.point_size
                / model.tick_size
                * model.tick_value_per_lot
                * position.volume
            )
            estimated_commission = model.commission_per_lot_round_turn * position.volume
            equity += (
                unrealized
                - position.entry_slippage_cost
                - estimated_exit_slippage
                - estimated_commission
                + position.accumulated_swap
            )
        self._equity_curve.append(equity)
        self._peak_equity = max(self._peak_equity, equity)
        if self._peak_equity > 0:
            drawdown = (self._peak_equity - equity) / self._peak_equity
            self._max_drawdown = max(self._max_drawdown, drawdown)

    def finalize(self, last_development_bar: BarObservation) -> None:
        """Close any remaining position at the last development close, never the holdout."""
        if self._finalized:
            return
        if self._position is not None:
            spread = Decimal(self._spread_points(last_development_bar)) * self.cost_model.point_size
            exit_reference = (
                last_development_bar.close
                if self._position.side == "BUY"
                else last_development_bar.close + spread
            )
            self._close_position(last_development_bar, exit_reference, "END_OF_WINDOW")
        self._finalized = True

    def acceptance_passed(self) -> bool:
        summary = self.summary()
        profit_factor = summary["profit_factor"]
        return (
            summary["closed_trades"] >= self.cost_model.minimum_closed_trades
            and profit_factor is not None
            and Decimal(str(profit_factor)) >= self.cost_model.minimum_profit_factor
            and Decimal(str(summary["max_drawdown_fraction"]))
            <= self.cost_model.maximum_drawdown_fraction
            and self._rejected == 0
        )

    def summary(self) -> dict[str, Any]:
        net_values = [trade.net_pnl for trade in self._closed]
        winners = [value for value in net_values if value > 0]
        losers = [value for value in net_values if value < 0]
        gross_profit = sum(winners, Decimal("0"))
        gross_loss = abs(sum(losers, Decimal("0")))
        profit_factor = (
            gross_profit / gross_loss
            if gross_loss > 0
            else (Decimal("Infinity") if gross_profit > 0 else None)
        )
        return {
            "initial_balance": str(self.initial_balance),
            "final_balance": str(self.balance),
            "net_pnl": str(self.balance - self.initial_balance),
            "return_fraction": str((self.balance - self.initial_balance) / self.initial_balance),
            "closed_trades": len(self._closed),
            "winning_trades": len(winners),
            "losing_trades": len(losers),
            "win_rate": (
                str(Decimal(len(winners)) / Decimal(len(self._closed))) if self._closed else "0"
            ),
            "gross_profit_after_costs": str(gross_profit),
            "gross_loss_after_costs": str(gross_loss),
            "profit_factor": str(profit_factor) if profit_factor is not None else None,
            "commissions": str(sum((trade.commission for trade in self._closed), Decimal("0"))),
            "slippage_cost": str(
                sum((trade.slippage_cost for trade in self._closed), Decimal("0"))
            ),
            "swap": str(sum((trade.swap for trade in self._closed), Decimal("0"))),
            "rejected_opportunities": self._rejected,
            "max_drawdown_fraction": str(self._max_drawdown),
            "equity_curve_points": len(self._equity_curve),
            "exit_reasons": {
                reason: sum(trade.exit_reason == reason for trade in self._closed)
                for reason in ("STOP_LOSS", "TAKE_PROFIT", "TIME_EXIT", "END_OF_WINDOW")
            },
            "assumptions": {
                "ohlc_side": "bid",
                "intrabar_collision": "stop_loss_first",
                "missing_spread": "configured_default_spread_points",
                "commission": "round_turn_per_lot",
                "slippage": "adverse_per_side",
                "swap": "configured_per_lot_per_bar",
            },
            "cost_model": {
                "tick_size": str(self.cost_model.tick_size),
                "tick_value_per_lot": str(self.cost_model.tick_value_per_lot),
                "point_size": str(self.cost_model.point_size),
                "commission_per_lot_round_turn": str(
                    self.cost_model.commission_per_lot_round_turn
                ),
                "slippage_points_per_side": str(self.cost_model.slippage_points_per_side),
                "margin_per_lot": str(self.cost_model.margin_per_lot),
                "volume_min": str(self.cost_model.volume_min),
                "volume_max": str(self.cost_model.volume_max),
                "volume_step": str(self.cost_model.volume_step),
                "max_spread_points": self.cost_model.max_spread_points,
                "default_spread_points": self.cost_model.default_spread_points,
                "max_entry_deviation_ticks": str(
                    self.cost_model.max_entry_deviation_ticks
                ),
                "max_risk_per_trade_fraction": str(
                    self.cost_model.max_risk_per_trade_fraction
                ),
                "max_margin_usage_fraction": str(
                    self.cost_model.max_margin_usage_fraction
                ),
                "stops_level_points": self.cost_model.stops_level_points,
                "swap_per_lot_per_bar": str(self.cost_model.swap_per_lot_per_bar),
                "max_holding_bars": self.cost_model.max_holding_bars,
            },
        }
