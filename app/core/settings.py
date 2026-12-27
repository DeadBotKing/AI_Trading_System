"""Environment-backed configuration for the shared local LLM runtime."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass


class LocalLLMConfigurationError(ValueError):
    """Raised when local model settings are missing or invalid."""


@dataclass(frozen=True, slots=True)
class LocalLLMSettings:
    """Connection settings for a loopback OpenAI-compatible inference server."""

    base_url: str
    model: str
    api_key: str | None = None
    timeout_seconds: float = 60.0
    max_response_bytes: int = 2_000_000

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> LocalLLMSettings:
        """Read settings without loading files or making network requests."""
        source = os.environ if environ is None else environ
        base_url = source.get("LOCAL_LLM_BASE_URL", "").strip()
        model = source.get("LOCAL_LLM_MODEL", "").strip()
        api_key = source.get("LOCAL_LLM_API_KEY", "").strip() or None
        timeout_raw = source.get("LOCAL_LLM_TIMEOUT_SECONDS", "60").strip()
        max_response_raw = source.get("LOCAL_LLM_MAX_RESPONSE_BYTES", "2000000").strip()

        if not base_url:
            raise LocalLLMConfigurationError("LOCAL_LLM_BASE_URL must be configured")
        if not model:
            raise LocalLLMConfigurationError("LOCAL_LLM_MODEL must be configured")
        try:
            timeout_seconds = float(timeout_raw)
        except ValueError as exc:
            raise LocalLLMConfigurationError(
                "LOCAL_LLM_TIMEOUT_SECONDS must be numeric"
            ) from exc
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise LocalLLMConfigurationError(
                "LOCAL_LLM_TIMEOUT_SECONDS must be a finite positive number"
            )
        try:
            max_response_bytes = int(max_response_raw)
        except ValueError as exc:
            raise LocalLLMConfigurationError(
                "LOCAL_LLM_MAX_RESPONSE_BYTES must be an integer"
            ) from exc
        if not 1 <= max_response_bytes <= 10_000_000:
            raise LocalLLMConfigurationError(
                "LOCAL_LLM_MAX_RESPONSE_BYTES must be between 1 and 10000000"
            )

        return cls(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
        )
