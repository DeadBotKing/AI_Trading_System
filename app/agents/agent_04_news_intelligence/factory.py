"""Construction boundary for Agent 4's local-model-backed analyzer."""

from __future__ import annotations

import os
from collections.abc import Mapping

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_04_news_intelligence.analysis import NewsIntelligenceAnalyzer
from app.core.settings import LocalLLMConfigurationError, LocalLLMSettings


def build_news_intelligence_analyzer(
    environ: Mapping[str, str] | None = None,
) -> NewsIntelligenceAnalyzer:
    """Build Agent 4 in local-LLM or explicit fail-closed no-LLM mode."""
    source = os.environ if environ is None else environ
    enabled_raw = source.get("LOCAL_LLM_ENABLED", "true").strip().lower()
    if enabled_raw not in {"true", "1", "yes", "false", "0", "no"}:
        raise LocalLLMConfigurationError("LOCAL_LLM_ENABLED must be a boolean (true/false)")
    if enabled_raw in {"false", "0", "no"}:
        return NewsIntelligenceAnalyzer(None, model_version="no-llm-abstain-v1")

    settings = LocalLLMSettings.from_env(source)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
        max_response_bytes=settings.max_response_bytes,
    )
    return NewsIntelligenceAnalyzer(provider, model_version=settings.model)
