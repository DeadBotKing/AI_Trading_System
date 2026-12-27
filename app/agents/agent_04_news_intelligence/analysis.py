"""Schema-validated news intelligence extraction for Agent 4."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field, ValidationError, field_validator, model_validator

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


EventCategory = Literal[
    "central_bank",
    "inflation",
    "employment",
    "growth",
    "fiscal_policy",
    "geopolitical",
    "energy",
    "commodities",
    "corporate",
    "regulatory",
    "financial_stability",
    "trade",
    "supply_chain",
    "macro",
    "other",
    "unclassified",
]
ImpactHorizon = Literal[
    "immediate",
    "intraday",
    "short_term",
    "medium_term",
    "long_term",
    "unknown",
]


class NewsIntelligenceOutput(ContractModel):
    """Semantic fields the local model is allowed to generate."""

    entities: tuple[str, ...] = Field(default=(), max_length=32)
    instruments: tuple[str, ...] = Field(default=(), max_length=32)
    event_category: EventCategory
    sentiment: Literal["positive", "negative", "neutral", "mixed", "uncertain"]
    direction: Literal["bullish", "bearish", "mixed", "unknown"]
    relevance: Probability
    materiality: Probability
    impact_magnitude: Probability
    expected_horizon: ImpactHorizon
    freshness: Probability
    uncertainty: Probability
    evidence_spans: tuple[str, ...] = Field(default=(), max_length=16)

    @field_validator("entities", mode="before")
    @classmethod
    def normalize_entities(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if not isinstance(value, (list, tuple)):
            raise ValueError("entities must be a sequence of strings")
        normalized: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                raise ValueError("entities must contain only strings")
            entity = " ".join(item.split())
            if not entity or len(entity) > 128:
                raise ValueError("entity names must contain 1 to 128 characters")
            identity = entity.casefold()
            if identity not in seen:
                normalized.append(entity)
                seen.add(identity)
        if len(normalized) > 32:
            raise ValueError("at most 32 entities are allowed")
        return tuple(normalized)

    @field_validator("instruments", mode="before")
    @classmethod
    def normalize_instruments(cls, value: object) -> tuple[str, ...]:
        if value is None:
            return ()
        if not isinstance(value, (list, tuple)):
            raise ValueError("instruments must be a sequence of symbols")
        normalized: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                raise ValueError("instrument symbols must be strings")
            symbol = item.strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", symbol):
                raise ValueError("instrument symbols must use ticker-safe characters")
            identity = symbol.casefold()
            if identity not in seen:
                normalized.append(symbol)
                seen.add(identity)
        if len(normalized) > 32:
            raise ValueError("at most 32 instrument symbols are allowed")
        return tuple(normalized)

    @field_validator("event_category", mode="before")
    @classmethod
    def normalize_event_category(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("event_category must be a string")
        normalized = re.sub(r"[\\s-]+", "_", value.strip().lower())
        aliases = {
            "monetary_policy": "central_bank",
            "interest_rate": "central_bank",
            "rate_decision": "central_bank",
            "geopolitics": "geopolitical",
            "cpi": "inflation",
            "jobs": "employment",
            "earnings": "corporate",
        }
        return aliases.get(normalized, normalized)

    @field_validator("expected_horizon", mode="before")
    @classmethod
    def normalize_expected_horizon(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("expected_horizon must be a string")
        normalized = re.sub(r"[\\s-]+", "_", value.strip().lower())
        aliases = {
            "now": "immediate",
            "same_day": "intraday",
            "short": "short_term",
            "short_term_days": "short_term",
            "medium": "medium_term",
            "medium_term_weeks": "medium_term",
            "long": "long_term",
            "long_term_months": "long_term",
            "unspecified": "unknown",
        }
        return aliases.get(normalized, normalized)


class NewsIntelligence(NewsIntelligenceOutput):
    """Persisted assessment with provenance fields injected by the analyzer."""

    schema_version: Literal["1.1"] = "1.1"
    article_key: str = Field(min_length=1, max_length=256)
    confidence: Probability | None = None
    source_reliability: Probability = Decimal("0.5")
    source_trust_basis: str = Field(default="unrated", pattern=r"^(primary_official|unrated)$")
    source_metadata_sha256: str = Field(default="0" * 64, pattern=r"^[0-9a-f]{64}$")
    source_reliability_calibrated: bool = False
    semantic_scores_calibrated: bool = False
    analysis_status: str = Field(default="analyzed", pattern=r"^(analyzed|abstained)$")
    abstention_reason: str | None = Field(default=None, max_length=128)
    model_version: str = Field(min_length=1, max_length=128)
    assessed_at_utc: datetime

    @model_validator(mode="after")
    def validate_derived_and_uncalibrated_scores(self) -> NewsIntelligence:
        expected_confidence = Decimal("1") - self.uncertainty
        if self.confidence is None:
            object.__setattr__(self, "confidence", expected_confidence)
        elif self.confidence != expected_confidence:
            raise ValueError("confidence must equal 1 - uncertainty")
        if (
            self.source_reliability != Decimal("0.5")
            or self.source_reliability_calibrated
            or self.semantic_scores_calibrated
        ):
            raise ValueError("schema 1.1 semantic and source scores are not calibrated")
        return self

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
            relevance=Decimal("0"),
            materiality=Decimal("0"),
            impact_magnitude=Decimal("0"),
            confidence=Decimal("0"),
            expected_horizon="unknown",
            semantic_scores_calibrated=False,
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
                schema=NewsIntelligenceOutput.model_json_schema(),
                context=context,
            )
            values = dict(payload)
            values["schema_version"] = "1.1"
            values["article_key"] = article_key
            values["model_version"] = self._model_version
            values["confidence"] = None
            values["semantic_scores_calibrated"] = False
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
