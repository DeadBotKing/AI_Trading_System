"""Factory for Agent 9's local research candidate generator."""

from __future__ import annotations

from collections.abc import Mapping

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_09_research_learning.generator import ResearchCandidateGenerator
from app.core.settings import LocalLLMSettings

_RESEARCH_SYSTEM_PROMPT = (
    "You are a skeptical quantitative research analyst. Analyze only the supplied public "
    "source excerpts and closed-trade reviews. Separate observed evidence from hypotheses. "
    "Never invent citations, results, prices, or performance claims. Propose a falsifiable "
    "method with explicit assumptions, parameters, failure conditions, and limitations. "
    "Do not give executable trading instructions and do not change active configuration. "
    "Return only JSON matching the requested schema."
)


def build_local_research_candidate_generator(
    environ: Mapping[str, str] | None = None,
) -> ResearchCandidateGenerator:
    """Build Agent 9 against the configured loopback model endpoint; no cloud fallback."""
    settings = LocalLLMSettings.from_env(environ)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
        system_prompt=_RESEARCH_SYSTEM_PROMPT,
    )
    return ResearchCandidateGenerator(provider, model_version=settings.model)
