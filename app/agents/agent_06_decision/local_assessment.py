"""LLM explanation layer for Agent 6; deterministic consensus remains authoritative."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.adapters.llm.protocols import JsonAnalysisProvider
from app.agents.agent_05_forecasting.baseline import ForecastResult
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_06_decision.engine import DecisionResult
from app.domain.enums import DecisionAction


class DecisionNarrative(BaseModel):
    """Human-readable rationale bound to an already computed decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    action: DecisionAction
    thesis: str = Field(min_length=1, max_length=4000)
    invalidation_conditions: tuple[str, ...] = Field(min_length=1, max_length=12)
    evidence: tuple[str, ...] = Field(min_length=1, max_length=20)
    uncertainty: str = Field(min_length=1, max_length=2000)


class LocalDecisionExplainer:
    """Adds a constrained LLM rationale without granting decision authority."""

    def __init__(self, provider: JsonAnalysisProvider) -> None:
        self._provider = provider

    def explain(
        self,
        decision: DecisionResult,
        forecasts: Sequence[ForecastResult],
        scenario_forecasts: Sequence[ScenarioForecast] = (),
    ) -> DecisionNarrative:
        context: dict[str, Any] = {
            "instrument": decision.instrument,
            "as_of_utc": decision.as_of_utc.isoformat() if decision.as_of_utc else None,
            "deterministic_action": decision.action.value,
            "reason_codes": list(decision.reason_codes),
            "supporting_timeframes": list(decision.supporting_timeframes),
            "opposing_timeframes": list(decision.opposing_timeframes),
            "forecasts": [
                {
                    "timeframe": item.timeframe,
                    "direction": item.direction.value,
                    "agreement_score_not_probability": str(item.confidence_score),
                    "evidence": list(item.evidence),
                    "warnings": list(item.warnings),
                    "model_version": item.model_version,
                }
                for item in forecasts
            ],
            "scenario_forecasts": [
                {
                    "timeframe": item.timeframe,
                    "bullish_probability": str(item.bullish_probability),
                    "bearish_probability": str(item.bearish_probability),
                    "neutral_probability": str(item.neutral_probability),
                    "bullish_target": str(item.bullish_target),
                    "bearish_target": str(item.bearish_target),
                    "neutral_low": str(item.neutral_low),
                    "neutral_high": str(item.neutral_high),
                    "horizon_bars": item.horizon_bars,
                    "uncertainty": item.uncertainty,
                    "assumptions": list(item.assumptions),
                    "invalidation_conditions": list(item.invalidation_conditions),
                    "model_version": item.model_version,
                }
                for item in scenario_forecasts
            ],
        }
        result = self._provider.analyze(
            title=f"Explain deterministic {decision.action.value} assessment",
            text=json.dumps(context, ensure_ascii=False, sort_keys=True),
            schema=DecisionNarrative.model_json_schema(),
        )
        narrative = DecisionNarrative.model_validate(result)
        if narrative.action is not decision.action:
            raise ValueError("LLM narrative action conflicts with deterministic decision")
        allowed_evidence = {
            evidence for item in forecasts for evidence in item.evidence if evidence.strip()
        }
        allowed_evidence.update(
            evidence
            for item in scenario_forecasts
            for evidence in item.evidence
            if evidence.strip()
        )
        if any(evidence not in allowed_evidence for evidence in narrative.evidence):
            raise ValueError("LLM narrative evidence must exactly match supplied forecast evidence")
        return narrative
