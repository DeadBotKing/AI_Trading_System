"""Typed local-runtime configuration validation tests."""

import pytest
from app.core.settings import (
    DatabaseConfigurationError,
    DatabasePoolSettings,
    LocalLLMConfigurationError,
    LocalLLMSettings,
)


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


def test_database_pool_settings_use_bounded_safe_defaults() -> None:
    assert DatabasePoolSettings.from_env({}) == DatabasePoolSettings(
        pool_size=5, max_overflow=5
    )
    assert DatabasePoolSettings.from_env(
        {"DATABASE_POOL_SIZE": "8", "DATABASE_MAX_OVERFLOW": "12"}
    ) == DatabasePoolSettings(pool_size=8, max_overflow=12)


@pytest.mark.parametrize(
    "environment",
    [
        {"DATABASE_POOL_SIZE": "0"},
        {"DATABASE_POOL_SIZE": "51"},
        {"DATABASE_POOL_SIZE": "many"},
        {"DATABASE_MAX_OVERFLOW": "-1"},
        {"DATABASE_MAX_OVERFLOW": "101"},
        {"DATABASE_MAX_OVERFLOW": "many"},
    ],
)
def test_database_pool_settings_reject_invalid_values(
    environment: dict[str, str],
) -> None:
    with pytest.raises(DatabaseConfigurationError):
        DatabasePoolSettings.from_env(environment)
