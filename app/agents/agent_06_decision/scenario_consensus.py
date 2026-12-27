"""Deterministic Agent 6 gate for Agent 5's local-LLM scenario forecasts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal

from app.agents.agent_05_forecasting.baseline import ForecastResult
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_06_decision.engine import (
    REQUIRED_TIMEFRAMES,
    DecisionResult,
    decide,
)
from app.domain.enums import DecisionAction

MIN_DIRECTIONAL_PROBABILITY_GAP = Decimal("0.15")
_TIMEFRAME_MINUTES = {"M5": 5, "M15": 15, "H1": 60}


def _scenario_direction(forecast: ScenarioForecast) -> DecisionAction | None:
    """Return a directional vote only when the model's probability gap is material."""
    gap = forecast.bullish_probability - forecast.bearish_probability
    if gap >= MIN_DIRECTIONAL_PROBABILITY_GAP:
        return DecisionAction.BUY
    if gap <= -MIN_DIRECTIONAL_PROBABILITY_GAP:
        return DecisionAction.SELL
    return None


def decide_with_scenarios(
    technical_forecasts: Sequence[ForecastResult],
    scenario_forecasts: Sequence[ScenarioForecast],
) -> DecisionResult:
    """Require technical consensus and independent scenario agreement to propose a trade.

    LLM probabilities are subjective estimates, not calibrated probabilities.
    They are used only as a conservative confirmation gate. This function never
    creates order levels or risk approval.
    """
    technical_decision = decide(technical_forecasts)
    if technical_decision.action not in (DecisionAction.BUY, DecisionAction.SELL):
        return technical_decision

    if len(scenario_forecasts) != len(REQUIRED_TIMEFRAMES):
        return _blocked(technical_decision, "missing_or_extra_scenario_forecasts")

    instruments = {item.instrument for item in scenario_forecasts}
    timeframes = [item.timeframe for item in scenario_forecasts]
    timestamps = {item.as_of_utc for item in scenario_forecasts}
    if instruments != {technical_decision.instrument}:
        return _blocked(technical_decision, "scenario_instrument_mismatch")
    if len(timeframes) != len(set(timeframes)) or set(timeframes) != set(REQUIRED_TIMEFRAMES):
        return _blocked(technical_decision, "scenario_timeframe_mismatch")
    if timestamps != {technical_decision.as_of_utc}:
        return _blocked(technical_decision, "scenario_timestamp_mismatch")
    horizon_minutes = {
        item.horizon_bars * _TIMEFRAME_MINUTES[item.timeframe] for item in scenario_forecasts
    }
    if len(horizon_minutes) != 1:
        return _blocked(technical_decision, "scenario_horizon_mismatch")

    directions = [_scenario_direction(item) for item in scenario_forecasts]
    expected = technical_decision.action
    supporting = sum(direction is expected for direction in directions)
    opposing = sum(direction is not None and direction is not expected for direction in directions)
    if supporting < 2 or opposing:
        return _blocked(technical_decision, "scenario_confirmation_missing_or_conflicting")
    return technical_decision


def _blocked(decision: DecisionResult, reason: str) -> DecisionResult:
    return replace(
        decision,
        action=DecisionAction.NO_TRADE,
        reason_codes=(reason,),
        supporting_timeframes=(),
    )
