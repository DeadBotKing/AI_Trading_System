"""Local-model research candidate generation grounded in supplied evidence and trade reviews."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.adapters.llm.protocols import JsonAnalysisProvider
from app.agents.agent_09_research_learning.service import (
    ResearchArtifactError,
    ResearchCandidateSpec,
)


class ResearchEvidence(BaseModel):
    """A captured public source excerpt with a verifiable content digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_url: str = Field(min_length=8, max_length=2048)
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=20000)
    captured_at_utc: datetime
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("source_url")
    @classmethod
    def require_https_source(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or parsed.hostname is None
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("research evidence sources must be credential-free HTTPS URLs")
        return value

    @field_validator("captured_at_utc")
    @classmethod
    def captured_time_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("captured_at_utc must be UTC-aware")
        return value

    @field_validator("content_sha256")
    @classmethod
    def verify_content_digest(cls, value: str, info: ValidationInfo) -> str:
        content = info.data.get("text")
        if isinstance(content, str):
            actual = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if actual != value:
                raise ValueError("research evidence content hash does not match its text")
        return value


class ClosedTradeReviewEvidence(BaseModel):
    """Sanitized closed-trade review supplied to the research analyst."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    review_key: str = Field(min_length=1, max_length=160)
    instrument: str = Field(min_length=1, max_length=32)
    side: str = Field(pattern=r"^(BUY|SELL)$")
    net_pnl: Decimal
    closed_at_utc: datetime
    summary: str = Field(min_length=1, max_length=2000)
    reason_codes: tuple[str, ...] = Field(default=(), max_length=20)

    @field_validator("net_pnl")
    @classmethod
    def pnl_must_be_finite(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("net_pnl must be finite")
        return value

    @field_validator("closed_at_utc")
    @classmethod
    def closed_time_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("closed_at_utc must be UTC-aware")
        return value

    @field_validator("reason_codes")
    @classmethod
    def reason_codes_must_not_be_blank(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value.strip() for value in values):
            raise ValueError("reason_codes must not contain blank entries")
        return values


class ResearchCandidateGenerator:
    """Generate a testable hypothesis; never mutate strategy or model configuration."""

    def __init__(self, provider: JsonAnalysisProvider, *, model_version: str) -> None:
        if not model_version.strip():
            raise ValueError("model_version must not be empty")
        self._provider = provider
        self._model_version = model_version.strip()

    def generate(
        self,
        *,
        research_question: str,
        evidence: Sequence[ResearchEvidence],
        trade_reviews: Sequence[ClosedTradeReviewEvidence],
        instrument_scope: Sequence[str],
        timeframe_scope: Sequence[str],
        dataset_snapshot_sha256: str,
        research_cutoff_utc: datetime,
    ) -> ResearchCandidateSpec:
        if (
            research_cutoff_utc.tzinfo is None
            or research_cutoff_utc.utcoffset() != UTC.utcoffset(research_cutoff_utc)
        ):
            raise ResearchArtifactError("research_cutoff_utc must be UTC-aware")
        if not research_question.strip():
            raise ResearchArtifactError("research_question must not be empty")
        if not evidence or len(evidence) > 20:
            raise ResearchArtifactError("provide between 1 and 20 verified research sources")
        if not trade_reviews or len(trade_reviews) > 100:
            raise ResearchArtifactError("provide between 1 and 100 closed-trade reviews")
        if not instrument_scope or not timeframe_scope:
            raise ResearchArtifactError("instrument and timeframe scopes are required")
        if any(not item.strip() for item in (*instrument_scope, *timeframe_scope)):
            raise ResearchArtifactError("instrument/timeframe scopes must not contain blanks")
        if len(dataset_snapshot_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in dataset_snapshot_sha256
        ):
            raise ResearchArtifactError("dataset_snapshot_sha256 must be a SHA-256 digest")
        if len({item.review_key for item in trade_reviews}) != len(trade_reviews):
            raise ResearchArtifactError("trade review keys must be unique")
        if any(item.captured_at_utc > research_cutoff_utc for item in evidence):
            raise ResearchArtifactError("research evidence was captured after the research cutoff")
        if any(item.closed_at_utc > research_cutoff_utc for item in trade_reviews):
            raise ResearchArtifactError("trade review closed after the research cutoff")

        evidence_payload = [
            {
                "source_url": item.source_url,
                "title": item.title,
                "captured_at_utc": item.captured_at_utc.isoformat(),
                "content_sha256": item.content_sha256,
                "text": item.text,
            }
            for item in evidence
        ]
        review_payload = [
            {
                "review_key": item.review_key,
                "instrument": item.instrument,
                "side": item.side,
                "net_pnl": str(item.net_pnl),
                "closed_at_utc": item.closed_at_utc.isoformat(),
                "summary": item.summary,
                "reason_codes": list(item.reason_codes),
            }
            for item in trade_reviews
        ]
        supplied_sources = {item.source_url for item in evidence}
        raw = dict(
            self._provider.analyze(
                title=research_question,
                text=json.dumps(evidence_payload, ensure_ascii=False, sort_keys=True),
                schema=ResearchCandidateSpec.model_json_schema(),
                context={
                    "closed_trade_reviews": review_payload,
                    "instrument_scope": list(instrument_scope),
                    "timeframe_scope": list(timeframe_scope),
                    "dataset_snapshot_sha256": dataset_snapshot_sha256,
                    "research_cutoff_utc": research_cutoff_utc.isoformat(),
                    "model_version": self._model_version,
                    "safety_constraints": [
                        "propose hypotheses only",
                        "do not issue trading instructions",
                        "do not modify active configuration",
                        "cite only supplied source URLs",
                        "quote evidence spans exactly",
                        "do not use evidence or trade reviews after research_cutoff_utc",
                    ],
                },
            )
        )
        model_sources = raw.get("sources", list(supplied_sources))
        if not isinstance(model_sources, (list, tuple)) or not model_sources:
            raise ResearchArtifactError("model must return at least one source reference")
        if any(
            not isinstance(source, str) or source not in supplied_sources
            for source in model_sources
        ):
            raise ResearchArtifactError("model referenced a source that was not supplied")
        raw["sources"] = tuple(dict.fromkeys(model_sources))
        raw["instrument_scope"] = tuple(instrument_scope)
        raw["timeframe_scope"] = tuple(timeframe_scope)
        raw["dataset_snapshot_sha256"] = dataset_snapshot_sha256
        raw["research_cutoff_utc"] = research_cutoff_utc
        raw["research_model_version"] = self._model_version
        raw["trade_review_keys"] = tuple(item.review_key for item in trade_reviews)

        candidate = ResearchCandidateSpec.model_validate(raw)
        if not candidate.evidence_spans:
            raise ResearchArtifactError("candidate must include exact source evidence spans")
        source_texts = tuple(item.text for item in evidence) + tuple(
            item.summary for item in trade_reviews
        )
        for span in candidate.evidence_spans:
            if not any(span in source_text for source_text in source_texts):
                raise ResearchArtifactError(
                    "candidate evidence span is not an exact excerpt of supplied evidence"
                )
        return candidate
