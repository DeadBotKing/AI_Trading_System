"""Provider contracts shared by agents that consume structured local-model output."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol


class JsonAnalysisProvider(Protocol):
    """Return a JSON-object-like analysis for the supplied content and schema."""

    def analyze(
        self,
        *,
        title: str,
        text: str,
        schema: Mapping[str, Any],
        context: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]: ...
