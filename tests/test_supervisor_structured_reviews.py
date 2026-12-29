from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.agent_workspace.reviews import (
    SupervisorReviewStage,
    SupervisorStructuredReviewService,
)
from app.agent_workspace.supervisor import MasterSupervisorService
from app.agents.agent_09_research_learning.generator import ResearchEvidence
from app.data.models import Base, SupervisorRecord, TradeProposalRecord


NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
DECISION_HASH = "a" * 64
OUTCOME_HASH = "b" * 64
FORECAST_REF = "forecast:record-17"
OUTCOME_REF = "trade:outcome-29"


class FakeReviewProvider:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls = 0

    def analyze(self, *, title: str, text: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        assert "Master Supervisor" in title
        assert "allowed_evidence_refs" in text
        assert schema["type"] == "object"
        return self.payload


def _review_payload(*, evidence_ref: str = FORECAST_REF) -> dict[str, Any]:
    return {
        "summary": "The forecast needs additional out-of-sample calibration.",
        "findings": [
            {
                "agent_id": "agent_05",
                "fault_category": "forecast_calibration",
                "severity": "medium",
                "observation": (
                    "The reported confidence has not been validated "
                    "against realized outcomes."
                ),
                "root_cause_hypothesis": "The scenario probabilities may be overconfident.",
                "evidence_refs": [evidence_ref],
                "validation_tests": [
                    "Run the frozen forecast cohort through the calibration report."
                ],
            }
        ],
        "recommendations": [
            {
                "target_agent": "agent_05",
                "change_request": (
                    "Expose frozen scenario probabilities with exact target timestamps."
                ),
                "rationale": (
                    "Calibration must compare each probability with its matching realized horizon."
                ),
                "evidence_refs": [evidence_ref],
                "required_tests": ["Reject a realized price with a mismatched target timestamp."],
                "expected_effect": "Prevent invalid calibration samples from entering reports.",
                "requires_human_approval": True,
            }
        ],
        "teaching_notes": ["Do not interpret model confidence as calibrated probability."],
        "missing_evidence": ["A larger out-of-sample sample is required."],
        "confidence": "0.82",
    }


def _service(payload: dict[str, Any] | None = None) -> SupervisorStructuredReviewService:
    return SupervisorStructuredReviewService(
        provider=FakeReviewProvider(payload or _review_payload()),
        model_version="supervisor-local-test-v1",
    )


def _persist_proposal(session: Session, proposal_hash: str = DECISION_HASH) -> None:
    session.add(
        TradeProposalRecord(
            correlation_id="cycle-structured-review",
            proposal_sha256=proposal_hash,
            instrument="EURUSD",
            decision="BUY",
            payload={"action": "BUY", "proposal_sha256": proposal_hash},
            created_at_utc=NOW,
        )
    )
    session.flush()


def _database() -> tuple[Any, Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    _persist_proposal(session)
    session.commit()
    return engine, session


def test_supervisor_pre_post_and_self_reviews_are_linked_and_append_only() -> None:
    engine, session = _database()
    try:
        service = _service()
        pre_id = service.review(
            session,
            stage=SupervisorReviewStage.PRE_TRADE,
            decision_snapshot_hash=DECISION_HASH,
            context={"decision": {"agent_05": "BUY", "agent_06": "BUY"}},
            evidence_refs=(FORECAST_REF,),
            now_utc=NOW,
        )
        session.commit()
        pre = session.get(SupervisorRecord, pre_id)
        assert pre is not None
        assert pre.record_kind == "pre_trade_review"
        assert pre.payload["review_stage"] == "pre_trade"
        assert pre.payload["authority"].startswith("advisory_only")
        pre_hash = pre.content_hash

        post_payload = _review_payload(evidence_ref=OUTCOME_REF)
        post_id = _service(post_payload).review(
            session,
            stage=SupervisorReviewStage.POST_TRADE,
            decision_snapshot_hash=DECISION_HASH,
            outcome_snapshot_hash=OUTCOME_HASH,
            parent_review_content_hash=pre_hash,
            context={"outcome": {"realized_pnl": "-12.50", "exit_reason": "stop_loss"}},
            evidence_refs=(OUTCOME_REF,),
            now_utc=NOW + timedelta(minutes=5),
        )
        session.commit()
        post = session.get(SupervisorRecord, post_id)
        assert post is not None
        assert post.record_kind == "post_trade_review"
        assert post.payload["parent_review_content_hash"] == pre_hash
        assert post.payload["outcome_snapshot_hash"] == OUTCOME_HASH

        self_id = _service().review(
            session,
            stage=SupervisorReviewStage.SELF_EVALUATION,
            decision_snapshot_hash=DECISION_HASH,
            outcome_snapshot_hash=OUTCOME_HASH,
            parent_review_content_hash=post.content_hash,
            context={
                "self_evaluation": (
                    "Compare the original pre-trade findings "
                    "with the realized outcome."
                )
            },
            evidence_refs=(OUTCOME_REF,),
            now_utc=NOW + timedelta(minutes=6),
        )
        session.commit()
        self_review = session.get(SupervisorRecord, self_id)
        assert self_review is not None
        assert self_review.record_kind == "supervisor_self_eval"
        assert self_review.payload["parent_review_content_hash"] == post.content_hash

        records = session.scalars(
            select(SupervisorRecord).where(
                SupervisorRecord.decision_snapshot_hash == DECISION_HASH
            )
        ).all()
        assert len(records) == 3
        assert pre.content_hash == pre_hash
    finally:
        session.close()
        engine.dispose()


def test_supervisor_review_is_idempotent_for_identical_payload() -> None:
    engine, session = _database()
    try:
        service = _service()
        kwargs = {
            "stage": SupervisorReviewStage.PRE_TRADE,
            "decision_snapshot_hash": DECISION_HASH,
            "context": {"decision": "NO_TRADE"},
            "evidence_refs": (FORECAST_REF,),
            "now_utc": NOW,
        }
        first = service.review(session, **kwargs)
        session.commit()
        second = service.review(session, **kwargs)
        assert second == first
        assert session.scalar(select(SupervisorRecord.id)) == first
    finally:
        session.close()
        engine.dispose()


def test_supervisor_rejects_model_generated_evidence_not_supplied_by_caller() -> None:
    engine, session = _database()
    try:
        service = _service(_review_payload(evidence_ref="web:invented-source"))
        with pytest.raises(ValueError, match="outside the verified supplied reference set"):
            service.review(
                session,
                stage=SupervisorReviewStage.PRE_TRADE,
                decision_snapshot_hash=DECISION_HASH,
                context={"decision": "BUY"},
                evidence_refs=(FORECAST_REF,),
                now_utc=NOW,
            )
    finally:
        session.close()
        engine.dispose()


def test_supervisor_post_trade_review_requires_a_pre_trade_parent() -> None:
    engine, session = _database()
    try:
        with pytest.raises(ValueError, match="completed pre_trade_review"):
            _service().review(
                session,
                stage=SupervisorReviewStage.POST_TRADE,
                decision_snapshot_hash=DECISION_HASH,
                outcome_snapshot_hash=OUTCOME_HASH,
                parent_review_content_hash="c" * 64,
                context={"outcome": "closed"},
                evidence_refs=(OUTCOME_REF,),
                now_utc=NOW,
            )
    finally:
        session.close()
        engine.dispose()


def test_supervisor_rejects_parent_review_from_another_decision() -> None:
    engine, session = _database()
    try:
        pre_id = _service().review(
            session,
            stage=SupervisorReviewStage.PRE_TRADE,
            decision_snapshot_hash=DECISION_HASH,
            context={"decision": "BUY"},
            evidence_refs=(FORECAST_REF,),
            now_utc=NOW,
        )
        session.commit()
        pre = session.get(SupervisorRecord, pre_id)
        assert pre is not None
        _persist_proposal(session, "c" * 64)
        session.commit()

        with pytest.raises(ValueError, match="different decision snapshot"):
            _service().review(
                session,
                stage=SupervisorReviewStage.POST_TRADE,
                decision_snapshot_hash="c" * 64,
                outcome_snapshot_hash=OUTCOME_HASH,
                parent_review_content_hash=pre.content_hash,
                context={"outcome": "closed"},
                evidence_refs=(OUTCOME_REF,),
                now_utc=NOW + timedelta(minutes=1),
            )
    finally:
        session.close()
        engine.dispose()


def test_supervisor_self_evaluation_requires_a_post_trade_parent() -> None:
    engine, session = _database()
    try:
        pre_id = _service().review(
            session,
            stage=SupervisorReviewStage.PRE_TRADE,
            decision_snapshot_hash=DECISION_HASH,
            context={"decision": "BUY"},
            evidence_refs=(FORECAST_REF,),
            now_utc=NOW,
        )
        session.commit()
        pre = session.get(SupervisorRecord, pre_id)
        assert pre is not None

        with pytest.raises(ValueError, match="completed post_trade_review"):
            _service().review(
                session,
                stage=SupervisorReviewStage.SELF_EVALUATION,
                decision_snapshot_hash=DECISION_HASH,
                outcome_snapshot_hash=OUTCOME_HASH,
                parent_review_content_hash=pre.content_hash,
                context={"self_evaluation": "review"},
                evidence_refs=(OUTCOME_REF,),
                now_utc=NOW + timedelta(minutes=1),
            )
    finally:
        session.close()
        engine.dispose()


def test_supervisor_rejects_recommendation_that_bypasses_human_approval() -> None:
    engine, session = _database()
    try:
        payload = _review_payload()
        payload["recommendations"][0]["requires_human_approval"] = False
        with pytest.raises(ValueError):
            _service(payload).review(
                session,
                stage=SupervisorReviewStage.PRE_TRADE,
                decision_snapshot_hash=DECISION_HASH,
                context={"decision": "BUY"},
                evidence_refs=(FORECAST_REF,),
                now_utc=NOW,
            )
    finally:
        session.close()
        engine.dispose()


def test_supervisor_rejects_invalid_hashes_and_non_utc_timestamps() -> None:
    engine, session = _database()
    try:
        with pytest.raises(ValueError, match="SHA-256"):
            _service().review(
                session,
                stage=SupervisorReviewStage.PRE_TRADE,
                decision_snapshot_hash="not-a-hash",
                context={"decision": "BUY"},
                evidence_refs=(FORECAST_REF,),
                now_utc=NOW,
            )
        with pytest.raises(ValueError, match="timezone-aware UTC"):
            _service().review(
                session,
                stage=SupervisorReviewStage.PRE_TRADE,
                decision_snapshot_hash=DECISION_HASH,
                context={"decision": "BUY"},
                evidence_refs=(FORECAST_REF,),
                now_utc=datetime(2026, 12, 24, 9, 0),
            )
    finally:
        session.close()
        engine.dispose()


def test_master_supervisor_service_exposes_structured_review_stage() -> None:
    engine, session = _database()
    try:
        service = MasterSupervisorService(
            session_factory=sessionmaker(bind=engine),
            provider=FakeReviewProvider(_review_payload()),
            model_version="supervisor-local-test-v1",
        )
        record_id = service.review_stage(
            session,
            stage=SupervisorReviewStage.PRE_TRADE,
            decision_snapshot_hash=DECISION_HASH,
            context={"decision": "NO_TRADE"},
            evidence_refs=(FORECAST_REF,),
            now_utc=NOW,
        )
        session.commit()
        record = session.get(SupervisorRecord, record_id)
        assert record is not None
        assert record.record_kind == "pre_trade_review"
    finally:
        session.close()
        engine.dispose()


class FakeWebResearchProvider:
    def __init__(self, evidence: tuple[ResearchEvidence, ...]) -> None:
        self.evidence = evidence
        self.query: str | None = None

    def search(
        self,
        query: str,
        *,
        now_utc: datetime,
        max_results: int = 5,
    ) -> tuple[ResearchEvidence, ...]:
        assert now_utc.tzinfo is not None
        self.query = query
        return self.evidence[:max_results]


def test_master_supervisor_can_capture_web_evidence_for_agent_9() -> None:
    engine, session = _database()
    try:
        excerpt = "Research indicates that forecast calibration needs out-of-sample data."
        evidence = ResearchEvidence(
            source_url="https://example.com/forecast-calibration",
            title="Forecast Calibration",
            text=excerpt,
            captured_at_utc=NOW,
            content_sha256=hashlib.sha256(excerpt.encode()).hexdigest(),
        )
        web_provider = FakeWebResearchProvider((evidence,))
        service = MasterSupervisorService(
            session_factory=sessionmaker(bind=engine),
            provider=FakeReviewProvider(_review_payload()),
            model_version="supervisor-local-test-v1",
            web_research_provider=web_provider,
        )

        results = service.research_web(
            "forecast calibration",
            now_utc=NOW,
            max_results=3,
        )

        assert web_provider.query == "forecast calibration"
        assert results == (evidence,)
        assert results[0].content_sha256 == evidence.content_sha256
    finally:
        session.close()
        engine.dispose()


class FakeResearchSynthesisProvider:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def analyze(self, *, title: str, text: str, schema: dict[str, Any]) -> dict[str, Any]:
        assert "research" in title.lower()
        assert "allowed_evidence_refs" in text
        assert schema["type"] == "object"
        return self.payload


def _research_brief_payload(evidence_ref: str) -> dict[str, Any]:
    return {
        "summary": "The captured sources support explicit out-of-sample forecast calibration.",
        "findings": [
            {
                "claim": "Forecast probabilities should be assessed against realized outcomes.",
                "evidence_refs": [evidence_ref],
                "confidence": "0.9",
            }
        ],
        "teaching_notes": ["Model confidence is not a calibrated probability."],
        "recommendations": [
            {
                "target_agent": "agent_05",
                "lesson": (
                    "Persist scenario probabilities with their exact forecast target timestamps."
                ),
                "evidence_refs": [evidence_ref],
                "required_tests": ["Reject a realized outcome with a mismatched target timestamp."],
                "expected_effect": "Prevent invalid calibration samples.",
                "requires_human_approval": True,
            }
        ],
        "missing_evidence": ["A larger sample is needed before changing model weights."],
        "confidence": "0.88",
    }


def test_master_supervisor_persists_evidence_cited_web_research_brief() -> None:
    engine, session = _database()
    try:
        excerpt = "Probability forecasts should be evaluated on held-out outcomes."
        evidence = ResearchEvidence(
            source_url="https://example.com/calibration",
            title="Calibration Study",
            text=excerpt,
            captured_at_utc=NOW,
            content_sha256=hashlib.sha256(excerpt.encode()).hexdigest(),
        )
        evidence_ref = f"web:{evidence.content_sha256}"
        service = MasterSupervisorService(
            session_factory=sessionmaker(bind=engine),
            provider=FakeResearchSynthesisProvider(_research_brief_payload(evidence_ref)),
            model_version="supervisor-local-test-v1",
            web_research_provider=FakeWebResearchProvider((evidence,)),
        )

        result = service.research_and_summarize(
            "forecast probability calibration",
            now_utc=NOW,
            max_results=3,
        )
        record = session.get(SupervisorRecord, result["record_id"])

        assert record is not None
        assert record.record_kind == "web_research_brief"
        assert record.payload["evidence_refs"] == [evidence_ref]
        assert record.payload["brief"]["teaching_notes"] == [
            "Model confidence is not a calibrated probability."
        ]
        assert record.payload["brief"]["recommendations"][0]["requires_human_approval"] is True
        assert record.payload["authority"].startswith("advisory_only")
    finally:
        session.close()
        engine.dispose()


def test_master_supervisor_rejects_research_brief_with_invented_citations() -> None:
    engine, session = _database()
    try:
        excerpt = "A source excerpt."
        evidence = ResearchEvidence(
            source_url="https://example.com/source",
            title="Source",
            text=excerpt,
            captured_at_utc=NOW,
            content_sha256=hashlib.sha256(excerpt.encode()).hexdigest(),
        )
        service = MasterSupervisorService(
            session_factory=sessionmaker(bind=engine),
            provider=FakeResearchSynthesisProvider(_research_brief_payload("web:" + "f" * 64)),
            model_version="supervisor-local-test-v1",
            web_research_provider=FakeWebResearchProvider((evidence,)),
        )

        with pytest.raises(ValueError, match="outside the captured source set"):
            service.research_and_summarize(
                "forecast calibration",
                now_utc=NOW,
            )
    finally:
        session.close()
        engine.dispose()


def test_master_supervisor_web_research_brief_is_idempotent_for_same_capture() -> None:
    engine, session = _database()
    try:
        excerpt = "A source excerpt."
        evidence = ResearchEvidence(
            source_url="https://example.com/source",
            title="Source",
            text=excerpt,
            captured_at_utc=NOW,
            content_sha256=hashlib.sha256(excerpt.encode()).hexdigest(),
        )
        evidence_ref = f"web:{evidence.content_sha256}"
        service = MasterSupervisorService(
            session_factory=sessionmaker(bind=engine),
            provider=FakeResearchSynthesisProvider(_research_brief_payload(evidence_ref)),
            model_version="supervisor-local-test-v1",
            web_research_provider=FakeWebResearchProvider((evidence,)),
        )

        first = service.research_and_summarize("forecast calibration", now_utc=NOW)
        second = service.research_and_summarize("forecast calibration", now_utc=NOW)

        assert second["record_id"] == first["record_id"]
        records = session.scalars(
            select(SupervisorRecord).where(SupervisorRecord.record_kind == "web_research_brief")
        ).all()
        assert len(records) == 1
    finally:
        session.close()
        engine.dispose()
