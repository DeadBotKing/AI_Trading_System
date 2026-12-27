"""Tests for Agent 4's environment-backed local LLM factory."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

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
    assert settings.max_response_bytes == 2_000_000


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


def test_agent_4_factory_runs_analysis_through_local_chat_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def __init__(self, payload: bytes) -> None:
            self.payload = payload
            self.read_size: int | None = None

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, size: int = -1) -> bytes:
            self.read_size = size
            return self.payload

    responses: list[FakeResponse] = []

    def fake_urlopen(request: Any, timeout: float) -> FakeResponse:
        assert request.full_url == "http://127.0.0.1:8888/v1/chat/completions"
        assert timeout == 60
        result = {
            "entities": ["Federal Reserve"],
            "instruments": ["EURUSD"],
            "event_category": "central_bank",
            "sentiment": "neutral",
            "direction": "unknown",
            "impact_magnitude": "0.2",
            "relevance": "0.8",
            "materiality": "0.6",
            "expected_horizon": "intraday",
            "source_reliability": "0.9",
            "freshness": "1",
            "uncertainty": "0.3",
            "evidence_spans": ["rates remain unchanged"],
        }
        envelope = {"choices": [{"message": {"content": json.dumps(result)}}]}
        response = FakeResponse(json.dumps(envelope).encode("utf-8"))
        responses.append(response)
        return response

    monkeypatch.setattr("app.adapters.llm.openai_compatible.urlopen", fake_urlopen)
    analyzer = build_news_intelligence_analyzer(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "unsloth-local-model",
            "LOCAL_LLM_MAX_RESPONSE_BYTES": "4096",
        }
    )

    result = analyzer.analyze(
        article_key="wire:456",
        title="Central bank statement",
        text="The report says rates remain unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
    )

    assert result.article_key == "wire:456"
    assert result.model_version == "unsloth-local-model"
    assert result.direction == "unknown"
    assert result.evidence_spans == ("rates remain unchanged",)
    assert responses[0].read_size == 4097



def test_agent_4_supports_explicit_no_llm_abstention_without_endpoint_configuration() -> None:
    analyzer = build_news_intelligence_analyzer({"LOCAL_LLM_ENABLED": "false"})

    result = analyzer.analyze(
        article_key="wire:no-llm",
        title="Central bank statement",
        text="Policy rate remains unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        source_context={"trust_basis": "primary_official"},
    )

    assert result.analysis_status == "abstained"
    assert result.direction == "unknown"
    assert result.sentiment == "uncertain"
    assert result.uncertainty == 1
    assert result.evidence_spans == ()
    assert result.model_version == "no-llm-abstain-v1"


def test_agent_4_rejects_invalid_no_llm_switch() -> None:
    with pytest.raises(LocalLLMConfigurationError, match="LOCAL_LLM_ENABLED"):
        build_news_intelligence_analyzer({"LOCAL_LLM_ENABLED": "sometimes"})



@pytest.mark.parametrize(
    "max_response_bytes",
    ["0", "-1", "10000001", "not-an-integer", "1.5"],
)
def test_settings_reject_invalid_max_response_bytes(max_response_bytes: str) -> None:
    with pytest.raises(LocalLLMConfigurationError, match="LOCAL_LLM_MAX_RESPONSE_BYTES"):
        LocalLLMSettings.from_env(
            {
                "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
                "LOCAL_LLM_MODEL": "local-model",
                "LOCAL_LLM_MAX_RESPONSE_BYTES": max_response_bytes,
            }
        )


def test_settings_accept_configured_max_response_bytes() -> None:
    settings = LocalLLMSettings.from_env(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_MAX_RESPONSE_BYTES": "4096",
        }
    )

    assert settings.max_response_bytes == 4096
