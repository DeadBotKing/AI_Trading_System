"""Structured local-LLM scenario forecasts for Agent 5.

The language model proposes conditional scenarios; it does not produce a
calibrated probability or an executable trade instruction.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.adapters.llm.protocols import JsonAnalysisProvider
from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet

FORECAST_SCHEMA_VERSION = "local-scenarios-v1"
_SYSTEM_PROMPT = (
    "You are a cautious quantitative market analyst. Produce conditional "
    "scenario analysis, not certainty or trading instructions. Use only the "
    "provided point-in-time market data. Never invent a current price, indicator, "
    "event, or evidence. Scenario probabilities are subjective model estimates, "
    "not statistically calibrated probabilities. Respect the supplied JSON schema."
)


class ScenarioForecast(BaseModel):
    """Validated, non-executable three-scenario price outlook."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    instrument: str = Field(min_length=1, max_length=32)
    timeframe: str = Field(min_length=1, max_length=8)
    as_of_utc: datetime
    horizon_bars: int = Field(ge=1, le=1000)
    bullish_probability: Decimal = Field(ge=0, le=1)
    bearish_probability: Decimal = Field(ge=0, le=1)
    neutral_probability: Decimal = Field(ge=0, le=1)
    bullish_target: Decimal = Field(gt=0)
    bearish_target: Decimal = Field(gt=0)
    neutral_low: Decimal = Field(gt=0)
    neutral_high: Decimal = Field(gt=0)
    confidence: Decimal = Field(ge=0, le=1)
    uncertainty: str = Field(min_length=1, max_length=2000)
    assumptions: tuple[str, ...] = Field(min_length=1, max_length=12)
    invalidation_conditions: tuple[str, ...] = Field(min_length=1, max_length=12)
    evidence: tuple[str, ...] = Field(min_length=1, max_length=20)
    model_version: str = Field(min_length=1, max_length=128)
    schema_version: str = FORECAST_SCHEMA_VERSION

    @model_validator(mode="after")
    def validate_scenarios(self) -> "ScenarioForecast":
        total = self.bullish_probability + self.bearish_probability + self.neutral_probability
        if abs(total - Decimal("1")) > Decimal("0.001"):
            raise ValueError("scenario probabilities must sum to 1")
        if self.bearish_target >= self.bullish_target:
            raise ValueError("bearish_target must be below bullish_target")
        if self.neutral_low > self.neutral_high:
            raise ValueError("neutral_low must not exceed neutral_high")
        return self


class LocalScenarioForecaster:
    """Calls a loopback-only provider and validates its scenario response."""

    def __init__(self, provider: JsonAnalysisProvider, *, model_version: str) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be empty")
        self._provider = provider
        self._model_version = model_version.strip()

    def forecast(self, features: QuantFeatureSet) -> ScenarioForecast:
        values = features.values
        close = values.get("last_close")
        atr = values.get("atr_14")
        if not isinstance(close, Decimal) or close <= 0:
            raise ValueError("quant features must include a positive last_close")
        if not isinstance(atr, Decimal) or atr <= 0:
            raise ValueError("quant features must include a positive atr_14")
        if features.warnings:
            raise ValueError("quant features contain warnings; refusing LLM forecast")

        context: dict[str, Any] = {
            "instrument": features.instrument,
            "timeframe": features.timeframe.value,
            "as_of_utc": features.as_of_utc.isoformat(),
            "sample_size": features.sample_size,
            "last_close": str(close),
            "atr_14": str(atr),
            "feature_version": features.feature_version,
            "features": {
                key: str(value) if isinstance(value, Decimal) else value
                for key, value in values.items()
            },
        }
        schema = ScenarioForecast.model_json_schema()
        schema["properties"]["model_version"] = {"type": "string"}
        result: Mapping[str, Any] = self._provider.analyze(
            title=f"Conditional price scenarios for {features.instrument} {features.timeframe.value}",
            text=json.dumps(context, ensure_ascii=False, sort_keys=True),
            schema=schema,
        )
        forecast = ScenarioForecast.model_validate(result)
        if forecast.instrument != features.instrument:
            raise ValueError("model forecast instrument does not match input")
        if forecast.timeframe != features.timeframe.value:
            raise ValueError("model forecast timeframe does not match input")
        if forecast.as_of_utc != features.as_of_utc:
            raise ValueError("model forecast timestamp does not match input")
        if forecast.bearish_target >= close:
            raise ValueError("bearish target must be below the latest close")
        if forecast.bullish_target <= close:
            raise ValueError("bullish target must be above the latest close")
        if not forecast.neutral_low <= close <= forecast.neutral_high:
            raise ValueError("neutral range must contain the latest close")
        return forecast.model_copy(update={"model_version": self._model_version})
