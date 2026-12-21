"""Schema-validated news intelligence extraction for Agent 4."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol

from pydantic import Field, field_validator

from app.domain.contracts import ContractModel, Probability


class NewsIntelligence(ContractModel):
    article_key: str = Field(min_length=1, max_length=256)
    entities: tuple[str, ...] = ()
    instruments: tuple[str, ...] = ()
    event_category: str = Field(min_length=1, max_length=64)
    sentiment: str = Field(pattern=r"^(positive|negative|neutral|mixed|uncertain)$")
    direction: str = Field(pattern=r"^(bullish|bearish|mixed|unknown)$")
    impact_magnitude: Probability
    expected_horizon: str = Field(min_length=1, max_length=64)
    source_reliability: Probability
    freshness: Probability
    uncertainty: Probability
    evidence_spans: tuple[str, ...] = ()
    model_version: str = Field(min_length=1, max_length=128)
    assessed_at_utc: datetime

    @field_validator("assessed_at_utc")
    @classmethod
    def assessed_time_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("assessed_at_utc must be UTC-aware")
        return value


class NewsAnalysisProvider(Protocol):
    """Shared local-model adapter; providers return structured JSON-like data."""

    def analyze(self, *, title: str, text: str, schema: Mapping[str, Any]) -> Mapping[str, Any]:
        ...


class NewsIntelligenceAnalyzer:
    """Validate local-model output and bind evidence to the supplied article."""

    def __init__(self, provider: NewsAnalysisProvider, *, model_version: str) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be empty")
        self._provider = provider
        self._model_version = model_version

    def analyze(
        self,
        *,
        article_key: str,
        title: str,
        text: str,
        assessed_at_utc: datetime | None = None,
    ) -> NewsIntelligence:
        if not article_key.strip() or not title.strip() or not text.strip():
            raise ValueError("article identity, title and text are required")
        assessed = assessed_at_utc or datetime.now(UTC)
        if assessed.tzinfo is None or assessed.utcoffset() != UTC.utcoffset(assessed):
            raise ValueError("assessed_at_utc must be UTC-aware")
        payload = self._provider.analyze(
            title=title,
            text=text,
            schema=NewsIntelligence.model_json_schema(),
        )
        values = dict(payload)
        values["article_key"] = article_key
        values["model_version"] = self._model_version
        values["assessed_at_utc"] = assessed
        result = NewsIntelligence.model_validate(values)
        for span in result.evidence_spans:
            if not span.strip() or span not in text:
                raise ValueError("evidence spans must be exact substrings of article text")
        return result
