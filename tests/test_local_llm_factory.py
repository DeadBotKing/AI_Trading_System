"""Tests for Agent 4's environment-backed local LLM factory."""

from __future__ import annotations

import pytest

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agents.agent_04_news_intelligence.factory import build_news_intelligence_analyzer
from app.core.settings import LocalLLMConfigurationError, LocalLLMSettings


def test_settings_require_local_endpoint_and_model() -> None:
    with pytest.raises(LocalLLMConfigurationError, match="LOCAL_LLM_BASE_URL"):
        LocalLLMSettings.from_env({})

    with pytest.raises(LocalLLMConfigurationError, match="LOCAL_LLM_MODEL"):
        LocalLLMSettings.from_env({"LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1"})


def test_settings_parse_optional_key_and_timeout() -> None:
    settings = LocalLLMSettings.from_env(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "unsloth-local-model",
            "LOCAL_LLM_API_KEY": "local-secret",
            "LOCAL_LLM_TIMEOUT_SECONDS": "15.5",
        }
    )

    assert settings.model == "unsloth-local-model"
    assert settings.api_key == "local-secret"
    assert settings.timeout_seconds == 15.5


@pytest.mark.parametrize("timeout", ["0", "-1", "nan", "inf", "not-a-number"])
def test_settings_reject_invalid_timeout(timeout: str) -> None:
    with pytest.raises(LocalLLMConfigurationError, match="LOCAL_LLM_TIMEOUT_SECONDS"):
        LocalLLMSettings.from_env(
            {
                "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
                "LOCAL_LLM_MODEL": "local-model",
                "LOCAL_LLM_TIMEOUT_SECONDS": timeout,
            }
        )


def test_agent_4_factory_builds_local_analyzer_without_network_io() -> None:
    analyzer = build_news_intelligence_analyzer(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "unsloth-local-model",
        }
    )

    assert analyzer is not None


def test_agent_4_factory_rejects_remote_endpoint() -> None:
    with pytest.raises(ValueError, match="loopback"):
        build_news_intelligence_analyzer(
            {
                "LOCAL_LLM_BASE_URL": "https://api.example.com/v1",
                "LOCAL_LLM_MODEL": "remote-model",
            }
        )


def test_provider_factory_constructs_expected_local_provider() -> None:
    provider = OpenAICompatibleNewsProvider(
        base_url="http://localhost:8888/v1",
        model="local-model",
    )

    assert provider is not None
