"""Tests for cost-aware, conservative Agent 10 OHLC execution simulation."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_10_testing_evaluation.simulation import (
    BarExecutionSimulator,
    ExecutionCostModel,
    SimulationInputError,
)
from app.agents.agent_10_testing_evaluation.walk_forward import BarObservation

START = datetime(2026, 12, 1, tzinfo=UTC)


def _costs(**overrides):
    values = {
        "tick_size": Decimal("0.0001"),
        "tick_value_per_lot": Decimal("10"),
        "point_size": Decimal("0.0001"),
        "commission_per_lot_round_turn": Decimal("7"),
        "slippage_points_per_side": Decimal("1"),
        "margin_per_lot": Decimal("1000"),
        "volume_min": Decimal("0.01"),
        "volume_max": Decimal("10"),
        "volume_step": Decimal("0.01"),
        "max_spread_points": 3,
        "default_spread_points": 2,
        "max_entry_deviation_ticks": Decimal("2"),
        "max_risk_per_trade_fraction": Decimal("0.02"),
        "max_margin_usage_fraction": Decimal("0.8"),
        "minimum_closed_trades": 1,
        "minimum_profit_factor": Decimal("1"),
        "maximum_drawdown_fraction": Decimal("0.2"),
    }
    values.update(overrides)
    return ExecutionCostModel(**values)


def _bar(
    index: int,
    *,
    open_price: str = "1.1000",
    high: str = "1.1040",
    low: str = "1.0990",
    close: str = "1.1030",
    spread_points: int = 2,
) -> BarObservation:
    event = START + timedelta(minutes=15 * index)
    return BarObservation(
        instrument="EURUSD",
        timeframe="M15",
        event_time_utc=event,
        available_at_utc=event + timedelta(seconds=2),
        open=Decimal(open_price),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        source_record_id=f"simulator-fixture:{index}",
        source_content_hash="a" * 64,
        spread_points=spread_points,
    )


def _buy_prediction(**overrides):
    values = {
        "action": "BUY",
        "entry_price": "1.1002",
        "stop_loss": "1.0980",
        "take_profit": "1.1030",
        "volume": "0.1",
        "expires_at_utc": (START + timedelta(days=1)).isoformat(),
    }
    values.update(overrides)
    return values


def test_buy_trade_uses_spread_slippage_and_round_turn_commission() -> None:
    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=_costs(),
    )
    result = simulator(_buy_prediction(), _bar(0))

    assert result["trade_closed"] is True
    assert result["exit_reason"] == "TAKE_PROFIT"
    summary = simulator.summary()
    assert summary["closed_trades"] == 1
    assert Decimal(summary["commissions"]) == Decimal("0.7")
    assert Decimal(summary["slippage_cost"]) == Decimal("2")
    assert Decimal(summary["net_pnl"]) == Decimal("25.3")
    assert simulator.acceptance_passed() is True


def test_stop_loss_wins_when_stop_and_target_are_both_touched_in_one_bar() -> None:
    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=_costs(),
    )
    result = simulator(
        _buy_prediction(),
        _bar(0, high="1.1040", low="1.0970", close="1.1000"),
    )

    assert result["exit_reason"] == "STOP_LOSS"
    assert Decimal(simulator.summary()["net_pnl"]) < 0
    assert simulator.summary()["exit_reasons"]["STOP_LOSS"] == 1


@pytest.mark.parametrize(
    ("prediction", "spread", "reason"),
    [
        (_buy_prediction(volume="0.015"), 2, "volume_not_aligned"),
        (_buy_prediction(), 10, "spread_limit"),
        (_buy_prediction(expires_at_utc=(START - timedelta(seconds=1)).isoformat()), 2, "expired"),
        (_buy_prediction(volume="10"), 2, "trade_risk_budget"),
    ],
)
def test_non_executable_orders_are_rejected(
    prediction: dict[str, str], spread: int, reason: str
) -> None:
    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=_costs(max_risk_per_trade_fraction=Decimal("0.0025")),
    )
    result = simulator(prediction, _bar(0, spread_points=spread))

    assert result["passed"] is False
    assert reason in result["reject_reason"]
    assert simulator.summary()["rejected_opportunities"] == 1


def test_open_trade_is_force_closed_at_development_window_end() -> None:
    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=_costs(max_holding_bars=20),
    )
    first = simulator(
        _buy_prediction(take_profit="1.1100"),
        _bar(0, high="1.1020", low="1.0990", close="1.1010"),
    )
    assert first["trade_closed"] is False
    simulator.finalize(_bar(0, high="1.1020", low="1.0990", close="1.1010"))
    assert simulator.summary()["closed_trades"] == 1
    assert simulator.summary()["exit_reasons"]["END_OF_WINDOW"] == 1


def test_simulator_rejects_non_chronological_bars() -> None:
    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=_costs(),
    )
    simulator({"action": "NO_TRADE"}, _bar(1))
    with pytest.raises(SimulationInputError, match="chronological"):
        simulator({"action": "NO_TRADE"}, _bar(0))
