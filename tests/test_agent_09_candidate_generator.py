"""Tests for grounded local-model research candidate generation."""

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_09_research_learning.generator import (
    ClosedTradeReviewEvidence,
    ResearchCandidateGenerator,
    ResearchEvidence,
)
from app.agents.agent_09_research_learning.service import ResearchArtifactError

NOW = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
SOURCE_URL = "https://example.org/research/volatility-breakouts"
SOURCE_TEXT = "Volatility-normalized breakout filters reduced false signals in range-bound markets."


def _evidence() -> ResearchEvidence:
    return ResearchEvidence(
        source_url=SOURCE_URL,
        title="Volatility-normalized breakout filters",
        text=SOURCE_TEXT,
        captured_at_utc=NOW,
        content_sha256=hashlib.sha256(SOURCE_TEXT.encode("utf-8")).hexdigest(),
    )


def _review() -> ClosedTradeReviewEvidence:
    return ClosedTradeReviewEvidence(
        review_key="closed-trade-review-001",
        instrument="EURUSD",
        side="BUY",
        net_pnl=Decimal("-12.50"),
        closed_at_utc=NOW,
        summary="The breakout entry failed after volatility contracted into a narrow range.",
        reason_codes=("RANGE_REGIME", "FALSE_BREAKOUT"),
    )


def _model_payload() -> dict[str, object]:
    return {
        "title": "Range-aware volatility breakout filter",
        "hypothesis": (
            "A volatility-normalized breakout confirmation may reduce false signals "
            "during range-bound market regimes."
        ),
        "method": "Require ATR-normalized close confirmation and a range-regime veto.",
        "sources": [SOURCE_URL],
        "assumptions": ["The supplied bars are closed and point-in-time visible."],
        "instrument_scope": ["SHOULD_BE_OVERRIDDEN"],
        "timeframe_scope": ["SHOULD_BE_OVERRIDDEN"],
        "market_regimes": ["range", "transition"],
        "parameters": {"atr_multiple": 1.5, "confirmation_bars": 2},
        "dataset_snapshot_sha256": "0" * 64,
        "limitations": ["The historical sample may not represent every market regime."],
        "implementation_reference": None,
        "evidence_spans": ["reduced false signals in range-bound markets"],
    }


class FakeResearchProvider:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.context: dict[str, object] | None = None

    def analyze(self, *, title, text, schema, context=None):
        self.context = dict(context or {})
        return self.payload


def _generator(
    payload: dict[str, object],
) -> tuple[ResearchCandidateGenerator, FakeResearchProvider]:
    provider = FakeResearchProvider(payload)
    return ResearchCandidateGenerator(provider, model_version="unsloth-local-test"), provider


def test_research_generator_binds_sources_reviews_snapshot_and_model_version() -> None:
    generator, provider = _generator(_model_payload())
    candidate = generator.generate(
        research_question="Find a robust way to reduce false breakouts.",
        evidence=(_evidence(),),
        trade_reviews=(_review(),),
        instrument_scope=("EURUSD",),
        timeframe_scope=("M15", "H1"),
        dataset_snapshot_sha256="a" * 64,
        research_cutoff_utc=NOW,
    )

    assert candidate.sources == (SOURCE_URL,)
    assert candidate.instrument_scope == ("EURUSD",)
    assert candidate.timeframe_scope == ("M15", "H1")
    assert candidate.dataset_snapshot_sha256 == "a" * 64
    assert candidate.research_cutoff_utc == NOW
    assert candidate.research_model_version == "unsloth-local-test"
    assert candidate.trade_review_keys == ("closed-trade-review-001",)
    assert candidate.evidence_spans == ("reduced false signals in range-bound markets",)
    assert provider.context is not None
    assert provider.context["safety_constraints"]


def test_research_generator_rejects_hallucinated_evidence_spans() -> None:
    payload = _model_payload()
    payload["evidence_spans"] = ["The method guarantees profitable trades."]
    generator, _ = _generator(payload)

    with pytest.raises(ResearchArtifactError, match="exact excerpt"):
        generator.generate(
            research_question="Investigate false breakouts.",
            evidence=(_evidence(),),
            trade_reviews=(_review(),),
            instrument_scope=("EURUSD",),
            timeframe_scope=("M15",),
            dataset_snapshot_sha256="b" * 64,
            research_cutoff_utc=NOW,
        )


def test_research_generator_rejects_unsupplied_source_references() -> None:
    payload = _model_payload()
    payload["sources"] = ["https://invented.example/paper"]
    generator, _ = _generator(payload)

    with pytest.raises(ResearchArtifactError, match="source that was not supplied"):
        generator.generate(
            research_question="Investigate false breakouts.",
            evidence=(_evidence(),),
            trade_reviews=(_review(),),
            instrument_scope=("EURUSD",),
            timeframe_scope=("M15",),
            dataset_snapshot_sha256="c" * 64,
            research_cutoff_utc=NOW,
        )


def test_research_evidence_rejects_modified_content_hash() -> None:
    with pytest.raises(ValueError, match="content hash does not match"):
        ResearchEvidence(
            source_url=SOURCE_URL,
            title="Tampered source",
            text=SOURCE_TEXT,
            captured_at_utc=NOW,
            content_sha256="d" * 64,
        )


def test_research_generator_rejects_evidence_and_reviews_after_cutoff() -> None:
    generator, _ = _generator(_model_payload())
    future_evidence = _evidence().model_copy(
        update={"captured_at_utc": NOW + timedelta(seconds=1)}
    )
    with pytest.raises(ResearchArtifactError, match="captured after the research cutoff"):
        generator.generate(
            research_question="Investigate false breakouts.",
            evidence=(future_evidence,),
            trade_reviews=(_review(),),
            instrument_scope=("EURUSD",),
            timeframe_scope=("M15",),
            dataset_snapshot_sha256="e" * 64,
            research_cutoff_utc=NOW,
        )

    future_review = _review().model_copy(
        update={"closed_at_utc": NOW + timedelta(seconds=1)}
    )
    with pytest.raises(ResearchArtifactError, match="closed after the research cutoff"):
        generator.generate(
            research_question="Investigate false breakouts.",
            evidence=(_evidence(),),
            trade_reviews=(future_review,),
            instrument_scope=("EURUSD",),
            timeframe_scope=("M15",),
            dataset_snapshot_sha256="e" * 64,
            research_cutoff_utc=NOW,
        )
