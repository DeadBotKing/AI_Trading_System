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

        return cls(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
        )
