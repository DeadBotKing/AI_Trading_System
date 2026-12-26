"""Construction boundary for Agent 4's local-model-backed analyzer."""

from __future__ import annotations

from collections.abc import Mapping

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_04_news_intelligence.analysis import NewsIntelligenceAnalyzer
from app.core.settings import LocalLLMSettings


def build_news_intelligence_analyzer(
    environ: Mapping[str, str] | None = None,
) -> NewsIntelligenceAnalyzer:
    """Build Agent 4 using only the configured local model; never use cloud fallback."""
    settings = LocalLLMSettings.from_env(environ)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
    )
    return NewsIntelligenceAnalyzer(provider, model_version=settings.model)
