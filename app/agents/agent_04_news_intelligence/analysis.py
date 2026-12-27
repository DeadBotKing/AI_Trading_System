"""Schema-validated news intelligence extraction for Agent 4."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field, ValidationError, field_validator

from app.adapters.llm.openai_compatible import LocalModelError
from app.adapters.llm.protocols import JsonAnalysisProvider
from app.domain.contracts import ContractModel, Probability


def source_metadata_sha256(context: Mapping[str, Any] | None) -> str:
    """Hash only the sanitized source context used for an assessment."""
    encoded = json.dumps(
        dict(context or {}),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class NewsIntelligence(ContractModel):
    schema_version: Literal["1.0"] = "1.0"
    article_key: str = Field(min_length=1, max_length=256)
    entities: tuple[str, ...] = ()
    instruments: tuple[str, ...] = ()
    event_category: str = Field(min_length=1, max_length=64)
    sentiment: str = Field(pattern=r"^(positive|negative|neutral|mixed|uncertain)$")
    direction: str = Field(pattern=r"^(bullish|bearish|mixed|unknown)$")
    impact_magnitude: Probability
    expected_horizon: str = Field(min_length=1, max_length=64)
    source_reliability: Probability
    source_trust_basis: str = Field(default="unrated", pattern=r"^(primary_official|unrated)$")
    source_metadata_sha256: str = Field(default="0" * 64, pattern=r"^[0-9a-f]{64}$")
    source_reliability_calibrated: bool = False
    freshness: Probability
    uncertainty: Probability
    evidence_spans: tuple[str, ...] = ()
    analysis_status: str = Field(default="analyzed", pattern=r"^(analyzed|abstained)$")
    abstention_reason: str | None = Field(default=None, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)
    assessed_at_utc: datetime

    @field_validator("assessed_at_utc")
    @classmethod
    def assessed_time_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("assessed_at_utc must be UTC-aware")
        return value


NewsAnalysisProvider = JsonAnalysisProvider


class NewsIntelligenceAnalyzer:
    """Validate local-model output and bind evidence to the supplied article."""

    def __init__(self, provider: NewsAnalysisProvider | None, *, model_version: str) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be empty")
        self._provider = provider
        self._model_version = model_version

    @property
    def model_version(self) -> str:
        """Return the pinned model identifier used for persisted assessments."""
        return self._model_version

    def _abstain(
        self,
        *,
        article_key: str,
        assessed_at_utc: datetime,
        trust_basis: str,
        source_context: Mapping[str, Any],
        reason: str,
    ) -> NewsIntelligence:
        """Return a machine-readable abstention without fabricating article evidence."""
        return NewsIntelligence(
            article_key=article_key,
            entities=(),
            instruments=(),
            event_category="unclassified",
            sentiment="uncertain",
            direction="unknown",
            impact_magnitude=Decimal("0"),
            expected_horizon="unknown",
            source_reliability=Decimal("0.5"),
            source_trust_basis=trust_basis,
            source_metadata_sha256=source_metadata_sha256(source_context),
            source_reliability_calibrated=False,
            freshness=Decimal("0"),
            uncertainty=Decimal("1"),
            evidence_spans=(),
            analysis_status="abstained",
            abstention_reason=reason,
            model_version=self._model_version,
            assessed_at_utc=assessed_at_utc,
        )

    def analyze(
        self,
        *,
        article_key: str,
        title: str,
        text: str,
        assessed_at_utc: datetime | None = None,
        source_context: Mapping[str, Any] | None = None,
    ) -> NewsIntelligence:
        if not article_key.strip() or not title.strip() or not text.strip():
            raise ValueError("article identity, title and text are required")
        assessed = assessed_at_utc or datetime.now(UTC)
        if assessed.tzinfo is None or assessed.utcoffset() != UTC.utcoffset(assessed):
            raise ValueError("assessed_at_utc must be UTC-aware")
        context = dict(source_context or {})
        trust_basis = context.get("trust_basis", "unrated")
        if trust_basis not in {"primary_official", "unrated"}:
            trust_basis = "unrated"
        if self._provider is None:
            return self._abstain(
                article_key=article_key,
                assessed_at_utc=assessed,
                trust_basis=trust_basis,
                source_context=context,
                reason="llm_disabled",
            )

        try:
            payload = self._provider.analyze(
                title=title,
                text=text,
                schema=NewsIntelligence.model_json_schema(),
                context=context,
            )
            values = dict(payload)
            values["article_key"] = article_key
            values["model_version"] = self._model_version
            values["assessed_at_utc"] = assessed
            values["source_trust_basis"] = trust_basis
            values["source_metadata_sha256"] = source_metadata_sha256(context)
            # Until historical calibration exists, do not trust a model-generated score.
            values["source_reliability"] = Decimal("0.5")
            values["source_reliability_calibrated"] = False
            values["analysis_status"] = "analyzed"
            values["abstention_reason"] = None
            result = NewsIntelligence.model_validate(values)
            if not result.evidence_spans or any(
                not span.strip() or span not in text for span in result.evidence_spans
            ):
                return self._abstain(
                    article_key=article_key,
                    assessed_at_utc=assessed,
                    trust_basis=trust_basis,
                    source_context=context,
                    reason="evidence_validation_failed",
                )
            return result
        except LocalModelError:
            return self._abstain(
                article_key=article_key,
                assessed_at_utc=assessed,
                trust_basis=trust_basis,
                source_context=context,
                reason="local_model_unavailable",
            )
        except (ValidationError, TypeError, ValueError):
            return self._abstain(
                article_key=article_key,
                assessed_at_utc=assessed,
                trust_basis=trust_basis,
                source_context=context,
                reason="invalid_model_output",
            )
