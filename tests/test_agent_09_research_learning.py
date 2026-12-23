"""Tests for Agent 9 immutable research lifecycle and human approval gate."""

from datetime import UTC, datetime

import pytest
from app.agents.agent_09_research_learning.service import (
    ResearchArtifactError,
    ResearchArtifactService,
    ResearchCandidateSpec,
    ResearchStatus,
)
from app.data.models import AuditEvent, Base, EvaluationRun
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

NOW = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)


def _spec() -> ResearchCandidateSpec:
    return ResearchCandidateSpec(
        title="Volatility-adjusted breakout filter",
        hypothesis=(
            "A volatility-normalized breakout filter may reduce false breakouts in range regimes."
        ),
        method="ATR-normalized close confirmation",
        sources=("https://example.org/paper",),
        assumptions=("OHLC bars are closed and point-in-time visible.",),
        instrument_scope=("EURUSD",),
        timeframe_scope=("M15",),
        market_regimes=("range", "transition"),
        parameters={"atr_multiple": 1.5, "confirmation_bars": 2},
        dataset_snapshot_sha256="a" * 64,
        limitations=("The sample may not represent all market regimes.",),
        implementation_reference="commit:abc123",
    )


def _db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, Session(engine, expire_on_commit=False)


def test_agent9_creates_content_addressed_investigation_idempotently() -> None:
    engine, session = _db()
    service = ResearchArtifactService()
    first = service.create_investigation(
        session,
        version_key="breakout-filter-v1",
        artifact_kind="strategy",
        spec=_spec(),
        now_utc=NOW,
    )
    second = service.create_investigation(
        session,
        version_key="breakout-filter-v1",
        artifact_kind="strategy",
        spec=_spec(),
        now_utc=NOW,
    )
    assert first.id == second.id
    assert first.status == ResearchStatus.INVESTIGATING.value
    assert first.artifact_sha256 == second.artifact_sha256
    assert service.verify_artifact(first)
    assert service.candidate_spec(first) == _spec()
    service.transition(
        session,
        version_key="breakout-filter-v1",
        target=ResearchStatus.CANDIDATE,
        now_utc=NOW,
        reason="candidate package assembled",
    )
    assert service.verify_artifact(first)
    session.rollback()
    engine.dispose()


def test_agent9_requires_agent10_validation_and_human_approval() -> None:
    engine, session = _db()
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="candidate-v2",
        artifact_kind="model",
        spec=_spec(),
        now_utc=NOW,
    )
    service.transition(
        session,
        version_key="candidate-v2",
        target=ResearchStatus.CANDIDATE,
        now_utc=NOW,
        reason="reproducible development experiment attached",
    )
    with pytest.raises(ResearchArtifactError, match="record_validation"):
        service.transition(
            session,
            version_key="candidate-v2",
            target=ResearchStatus.VALIDATED,
            now_utc=NOW,
            reason="manual shortcut",
        )
    from app.data.snapshots import SnapshotService

    snapshot = SnapshotService(session).create(
        snapshot_key="research-test-snapshot",
        as_of_utc=NOW,
        query_spec={"purpose": "test"},
        members=[],
    )
    session.add(
        EvaluationRun(
            run_key="eval-candidate-v2",
            dataset_snapshot_id=snapshot.id,
            protocol_version="walk-forward-sequential-v1",
            seed=42,
            status="completed",
            payload={
                "candidate_version_key": "candidate-v2",
                "passed": True,
                "final_holdout_accessed": False,
            },
        )
    )
    session.flush()
    eval_row = session.scalar(
        select(EvaluationRun).where(EvaluationRun.run_key == "eval-candidate-v2")
    )
    assert eval_row is not None
    eval_row.dataset_snapshot_id = snapshot.id
    session.flush()
    validated = service.record_validation(
        session,
        version_key="candidate-v2",
        evaluation_run_key="eval-candidate-v2",
        now_utc=NOW,
    )
    assert validated.status == ResearchStatus.VALIDATED.value
    service.record_human_promotion_approval(
        session,
        version_key="candidate-v2",
        human_actor="operator",
        approval_reference="change-ticket-123",
        now_utc=NOW,
    )
    assert validated.payload["promotion_approval"]["runtime_mutated"] is False
    assert session.scalars(select(AuditEvent)).all()
    session.rollback()
    engine.dispose()


def test_agent9_rejects_immutable_version_key_reuse_with_changed_content() -> None:
    engine, session = _db()
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="same-key",
        artifact_kind="strategy",
        spec=_spec(),
        now_utc=NOW,
    )
    changed = _spec().model_copy(update={"title": "Different strategy candidate"})
    with pytest.raises(ResearchArtifactError, match="different content"):
        service.create_investigation(
            session,
            version_key="same-key",
            artifact_kind="strategy",
            spec=changed,
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()


def test_agent9_detects_candidate_payload_tampering() -> None:
    engine, session = _db()
    service = ResearchArtifactService()
    row = service.create_investigation(
        session,
        version_key="tamper-check-v1",
        artifact_kind="strategy",
        spec=_spec(),
        now_utc=NOW,
    )
    row.payload["candidate"]["title"] = "tampered title"
    assert service.verify_artifact(row) is False
    with pytest.raises(ResearchArtifactError, match="hash verification"):
        service.candidate_spec(row)
    session.rollback()
    engine.dispose()
