"""Tests for Agent 6's deterministic scenario confirmation gate."""

from datetime import UTC, datetime
from decimal import Decimal

from app.agents.agent_05_forecasting.baseline import ForecastDirection, ForecastResult
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_06_decision.engine import decide
from app.agents.agent_06_decision.scenario_consensus import decide_with_scenarios
from app.domain.enums import DecisionAction

AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _technical(timeframe, direction):
    return ForecastResult(
        instrument="EURUSD",
        timeframe=timeframe,
        as_of_utc=AS_OF,
        direction=direction,
        confidence_score=Decimal("0.75"),
        up_votes=3 if direction is ForecastDirection.UP else 0,
        down_votes=3 if direction is ForecastDirection.DOWN else 0,
        neutral_votes=1 if direction is ForecastDirection.NEUTRAL else 0,
        total_votes=4,
        evidence=("technical evidence",),
        warnings=(),
        model_version="rules-v2",
        source_feature_version="quant-v2",
    )


def _scenario(timeframe, bullish="0.60", bearish="0.20"):
    return ScenarioForecast(
        instrument="EURUSD",
        timeframe=timeframe,
        as_of_utc=AS_OF,
        horizon_bars={"M5": 12, "M15": 4, "H1": 1}.get(timeframe, 12),
        bullish_probability=Decimal(bullish),
        bearish_probability=Decimal(bearish),
        neutral_probability=Decimal("1") - Decimal(bullish) - Decimal(bearish),
        bullish_target=Decimal("1.1030"),
        bearish_target=Decimal("1.0970"),
        neutral_low=Decimal("1.0990"),
        neutral_high=Decimal("1.1010"),
        confidence=Decimal("0.55"),
        uncertainty="Subjective scenario estimate.",
        assumptions=("No unpriced event.",),
        invalidation_conditions=("Break of support.",),
        evidence=("Quant features supplied.",),
        model_version="local-model",
    )


def _technical_bullish():
    return [
        _technical("M5", ForecastDirection.UP),
        _technical("M15", ForecastDirection.UP),
        _technical("H1", ForecastDirection.NEUTRAL),
    ]


def test_scenario_confirmation_allows_technical_buy():
    technical = _technical_bullish()
    scenarios = [_scenario("M5"), _scenario("M15"), _scenario("H1", "0.40", "0.35")]

    result = decide_with_scenarios(technical, scenarios)

    assert result.action is DecisionAction.BUY
    assert result == decide(technical)


def test_scenario_disagreement_blocks_technical_buy():
    technical = _technical_bullish()
    scenarios = [
        _scenario("M5"),
        _scenario("M15", "0.20", "0.60"),
        _scenario("H1", "0.40", "0.35"),
    ]

    result = decide_with_scenarios(technical, scenarios)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("scenario_confirmation_missing_or_conflicting",)


def test_scenario_forecasts_must_match_timeframes():
    technical = _technical_bullish()
    scenarios = [_scenario("M5"), _scenario("M15"), _scenario("D1")]

    result = decide_with_scenarios(technical, scenarios)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("scenario_timeframe_mismatch",)


def test_non_directional_technical_decision_is_not_overridden():
    technical = [
        _technical("M5", ForecastDirection.UP),
        _technical("M15", ForecastDirection.DOWN),
        _technical("H1", ForecastDirection.NEUTRAL),
    ]
    scenarios = [_scenario("M5"), _scenario("M15"), _scenario("H1")]

    result = decide_with_scenarios(technical, scenarios)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("conflicting_timeframe_directions",)

def test_scenario_consensus_rejects_different_elapsed_horizons() -> None:
    technical = _technical_bullish()
    scenarios = [
        _scenario("M5"),
        _scenario("M15").model_copy(update={"horizon_bars": 12}),
        _scenario("H1"),
    ]

    result = decide_with_scenarios(technical, scenarios)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("scenario_horizon_mismatch",)

