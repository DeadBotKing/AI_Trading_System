"""Factory for Agent 5's shared local Unsloth-compatible inference endpoint."""

from __future__ import annotations

from collections.abc import Mapping

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_05_forecasting.local_model import LocalScenarioForecaster
from app.core.settings import LocalLLMSettings

_FORECAST_SYSTEM_PROMPT = (
    "You are a cautious quantitative market analyst. Produce conditional price "
    "scenarios, not certainty or trading instructions. Use only supplied "
    "point-in-time data. Never invent prices or evidence. Probabilities are "
    "subjective estimates, not calibrated probabilities. If data_quality_status contains "
    "gap_candidate, explicitly state the unclassified gap as uncertainty; never assume "
    "the requested_horizon_bars may be changed; honor it exactly. "
    "it is a weekend or market closure. Follow the JSON schema."
)


def build_local_scenario_forecaster(
    environ: Mapping[str, str] | None = None,
) -> LocalScenarioForecaster:
    """Build the Agent 5 forecaster without network I/O or cloud fallback."""
    settings = LocalLLMSettings.from_env(environ)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
        system_prompt=_FORECAST_SYSTEM_PROMPT,
    )
    return LocalScenarioForecaster(provider, model_version=settings.model)
