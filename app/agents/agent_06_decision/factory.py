"""Factory for Agent 6's constrained local-model rationale layer."""

from __future__ import annotations

from collections.abc import Mapping

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_06_decision.local_assessment import LocalDecisionExplainer
from app.core.settings import LocalLLMSettings

_DECISION_SYSTEM_PROMPT = (
    "You explain a deterministic trading assessment. Never change its action, "
    "create entry/stop/target prices, authorize orders, or override risk controls. "
    "Use only supplied evidence and follow the JSON schema."
)


def build_local_decision_explainer(
    environ: Mapping[str, str] | None = None,
) -> LocalDecisionExplainer:
    """Build Agent 6's rationale provider with no cloud fallback."""
    settings = LocalLLMSettings.from_env(environ)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
        system_prompt=_DECISION_SYSTEM_PROMPT,
    )
    return LocalDecisionExplainer(provider)
