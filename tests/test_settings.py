"""Typed local-runtime configuration validation tests."""

import pytest
from app.core.settings import LocalLLMConfigurationError, LocalLLMSettings


def test_local_llm_settings_load_explicit_values_without_side_effects() -> None:
    settings = LocalLLMSettings.from_env(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-finance-model",
            "LOCAL_LLM_TIMEOUT_SECONDS": "12.5",
            "LOCAL_LLM_MAX_RESPONSE_BYTES": "4096",
            "LOCAL_LLM_API_KEY": "local-only-token",
        }
    )
    assert settings.base_url == "http://127.0.0.1:8888/v1"
    assert settings.model == "local-finance-model"
    assert settings.timeout_seconds == 12.5
    assert settings.max_response_bytes == 4096
    assert settings.api_key == "local-only-token"


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1"},
        {"LOCAL_LLM_MODEL": "local-model"},
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_TIMEOUT_SECONDS": "nan",
        },
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_TIMEOUT_SECONDS": "inf",
        },
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_MAX_RESPONSE_BYTES": "0",
        },
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_MAX_RESPONSE_BYTES": "10000001",
        },
    ],
)
def test_local_llm_settings_reject_missing_or_unsafe_values(
    environment: dict[str, str],
) -> None:
    with pytest.raises(LocalLLMConfigurationError):
        LocalLLMSettings.from_env(environment)
