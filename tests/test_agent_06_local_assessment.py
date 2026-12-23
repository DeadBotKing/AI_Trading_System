"""Tests for Agent 6's constrained local-model explanation layer."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from app.agents.agent_05_forecasting.baseline import ForecastDirection, ForecastResult
from app.agents.agent_06_decision.engine import decide
from app.agents.agent_06_decision.local_assessment import LocalDecisionExplainer
from app.domain.enums import DecisionAction


class FakeProvider:
    def __init__(self, result):
        self.result = result
        self.last_text = ""

    def analyze(self, *, title, text, schema):
        self.last_text = text
        return self.result


AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _forecast(timeframe, direction):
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
        evidence=("quant evidence",),
        warnings=(),
        model_version="local-model",
        source_feature_version="quant-v2",
    )


def _narrative(action="BUY"):
    return {
        "action": action,
        "thesis": "Two timeframes support the same direction.",
        "invalidation_conditions": ["A confirmed reversal in the supporting timeframes."],
        "evidence": ["quant evidence"],
        "uncertainty": "Market conditions can change rapidly.",
    }


def test_agent_6_llm_explains_but_does_not_change_deterministic_action():
    forecasts = [
        _forecast("M5", ForecastDirection.UP),
        _forecast("M15", ForecastDirection.UP),
        _forecast("H1", ForecastDirection.NEUTRAL),
    ]
    decision = decide(forecasts)
    result = LocalDecisionExplainer(FakeProvider(_narrative())).explain(decision, forecasts)

    assert decision.action is DecisionAction.BUY
    assert result.action is decision.action
    assert result.thesis.startswith("Two timeframes")


def test_agent_6_rejects_llm_action_override():
    forecasts = [
        _forecast("M5", ForecastDirection.UP),
        _forecast("M15", ForecastDirection.UP),
        _forecast("H1", ForecastDirection.NEUTRAL),
    ]
    decision = decide(forecasts)
    with pytest.raises(ValueError, match="conflicts"):
        LocalDecisionExplainer(FakeProvider(_narrative("SELL"))).explain(decision, forecasts)


def test_agent_6_does_not_accept_extra_execution_fields():
    forecasts = [
        _forecast("M5", ForecastDirection.UP),
        _forecast("M15", ForecastDirection.UP),
        _forecast("H1", ForecastDirection.NEUTRAL),
    ]
    decision = decide(forecasts)
    result = _narrative()
    result["entry_price"] = "1.1"
    with pytest.raises(ValueError):
        LocalDecisionExplainer(FakeProvider(result)).explain(decision, forecasts)


def test_agent_6_explainer_receives_scenario_forecasts_as_separate_context() -> None:
    from app.agents.agent_05_forecasting.local_model import ScenarioForecast

    forecasts = [
        _forecast("M5", ForecastDirection.UP),
        _forecast("M15", ForecastDirection.UP),
        _forecast("H1", ForecastDirection.NEUTRAL),
    ]
    decision = decide(forecasts)
    scenario = ScenarioForecast(
        instrument="EURUSD",
        timeframe="M5",
        as_of_utc=AS_OF,
        horizon_bars=12,
        bullish_probability=Decimal("0.6"),
        bearish_probability=Decimal("0.2"),
        neutral_probability=Decimal("0.2"),
        bullish_target=Decimal("1.11"),
        bearish_target=Decimal("1.09"),
        neutral_low=Decimal("1.099"),
        neutral_high=Decimal("1.101"),
        confidence=Decimal("0.6"),
        uncertainty="medium",
        assumptions=("fixture",),
        invalidation_conditions=("below 1.09",),
        evidence=("fixture evidence",),
        model_version="local-scenario-v1",
    )
    provider = FakeProvider(_narrative())
    LocalDecisionExplainer(provider).explain(decision, forecasts, [scenario])

    assert '"bullish_probability": "0.6"' in provider.last_text
    assert '"model_version": "local-scenario-v1"' in provider.last_text


def test_agent_6_rejects_hallucinated_narrative_evidence() -> None:
    forecasts = [
        _forecast("M5", ForecastDirection.UP),
        _forecast("M15", ForecastDirection.UP),
        _forecast("H1", ForecastDirection.NEUTRAL),
    ]
    decision = decide(forecasts)
    payload = _narrative()
    payload["evidence"] = ["unsupported event headline"]
    with pytest.raises(ValueError, match="exactly match"):
        LocalDecisionExplainer(FakeProvider(payload)).explain(decision, forecasts)
