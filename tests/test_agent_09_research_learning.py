"""Tests for Agent 9 immutable research lifecycle and human approval gate."""

from datetime import UTC, datetime, timedelta

import pytest
from app.agents.agent_09_research_learning.service import (
    ResearchArtifactError,
    ResearchArtifactService,
    ResearchCandidateSpec,
    ResearchStatus,
)
from app.data.models import AuditEvent, Base, EvaluationRun
from app.data.snapshots import SnapshotService
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

NOW = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)


def _spec(snapshot_sha256: str) -> ResearchCandidateSpec:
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
        dataset_snapshot_sha256=snapshot_sha256,
        research_cutoff_utc=NOW,
        limitations=("The sample may not represent all market regimes.",),
        implementation_reference="commit:abc123",
    )


def _db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, Session(engine, expire_on_commit=False)


def _snapshot(session: Session, key: str):
    return SnapshotService(session).create(
        snapshot_key=key,
        as_of_utc=NOW,
        query_spec={"purpose": "research-candidate"},
        members=[],
    )


def test_agent9_creates_content_addressed_investigation_idempotently() -> None:
    engine, session = _db()
    snapshot = _snapshot(session, "research-create-snapshot")
    service = ResearchArtifactService()
    first = service.create_investigation(
        session,
        version_key="breakout-filter-v1",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    second = service.create_investigation(
        session,
        version_key="breakout-filter-v1",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    assert first.id == second.id
    assert first.status == ResearchStatus.INVESTIGATING.value
    assert first.artifact_sha256 == second.artifact_sha256
    assert service.verify_artifact(first)
    assert service.candidate_spec(first) == _spec(snapshot.snapshot_sha256)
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
    snapshot = _snapshot(session, "research-validation-snapshot")
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="candidate-v2",
        artifact_kind="model",
        spec=_spec(snapshot.snapshot_sha256),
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
    session.add(
        EvaluationRun(
            run_key="eval-candidate-v2",
            dataset_snapshot_id=snapshot.id,
            protocol_version="walk-forward-sequential-v2",
            seed=42,
            status="completed",
            payload={
                "candidate_version_key": "candidate-v2",
                "validation_start_time_utc": NOW.isoformat(),
                "final_holdout_bars_reserved": 2,
                "predictions_frozen": 3,
                "scored_steps": 3,
                "run_metadata": {"research_cutoff_utc": NOW.isoformat()},
                "passed": True,
                "final_holdout_accessed": False,
            },
        )
    )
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
    snapshot = _snapshot(session, "research-immutable-snapshot")
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="same-key",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    changed = _spec(snapshot.snapshot_sha256).model_copy(
        update={"title": "Different strategy candidate"}
    )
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
    snapshot = _snapshot(session, "research-tamper-snapshot")
    service = ResearchArtifactService()
    row = service.create_investigation(
        session,
        version_key="tamper-check-v1",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    row.payload["candidate"]["title"] = "tampered title"
    assert service.verify_artifact(row) is False
    with pytest.raises(ResearchArtifactError, match="hash verification"):
        service.candidate_spec(row)
    session.rollback()
    engine.dispose()


def test_agent9_rejects_candidate_without_verified_dataset_snapshot() -> None:
    engine, session = _db()
    with pytest.raises(ResearchArtifactError, match="existing, verified dataset snapshot"):
        ResearchArtifactService().create_investigation(
            session,
            version_key="missing-snapshot-candidate",
            artifact_kind="strategy",
            spec=_spec("f" * 64),
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()


def test_agent9_rejects_evaluation_from_different_dataset_snapshot() -> None:
    engine, session = _db()
    candidate_snapshot = _snapshot(session, "research-candidate-snapshot")
    other_snapshot = _snapshot(session, "research-other-snapshot")
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="snapshot-bound-candidate",
        artifact_kind="strategy",
        spec=_spec(candidate_snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    service.transition(
        session,
        version_key="snapshot-bound-candidate",
        target=ResearchStatus.CANDIDATE,
        now_utc=NOW,
        reason="candidate is ready for independent evaluation",
    )
    session.add(
        EvaluationRun(
            run_key="wrong-snapshot-evaluation",
            dataset_snapshot_id=other_snapshot.id,
            protocol_version="walk-forward-sequential-v2",
            seed=42,
            status="completed",
            payload={
                "candidate_version_key": "snapshot-bound-candidate",
                "validation_start_time_utc": NOW.isoformat(),
                "final_holdout_bars_reserved": 2,
                "predictions_frozen": 3,
                "scored_steps": 3,
                "run_metadata": {"research_cutoff_utc": NOW.isoformat()},
                "passed": True,
                "final_holdout_accessed": False,
            },
        )
    )
    session.flush()
    with pytest.raises(ResearchArtifactError, match="exact verified dataset snapshot"):
        service.record_validation(
            session,
            version_key="snapshot-bound-candidate",
            evaluation_run_key="wrong-snapshot-evaluation",
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()


def test_agent9_rejects_research_cutoff_after_snapshot_as_of() -> None:
    engine, session = _db()
    snapshot = _snapshot(session, "research-cutoff-after-snapshot")
    invalid = _spec(snapshot.snapshot_sha256).model_copy(
        update={"research_cutoff_utc": NOW + timedelta(minutes=1)}
    )

    with pytest.raises(ResearchArtifactError, match="research cutoff must not be after"):
        ResearchArtifactService().create_investigation(
            session,
            version_key="cutoff-after-snapshot",
            artifact_kind="strategy",
            spec=invalid,
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()


def test_agent9_rejects_legacy_walk_forward_protocol_for_validation() -> None:
    engine, session = _db()
    snapshot = _snapshot(session, "research-old-protocol-snapshot")
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="old-protocol-candidate",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    service.transition(
        session,
        version_key="old-protocol-candidate",
        target=ResearchStatus.CANDIDATE,
        now_utc=NOW,
        reason="candidate ready",
    )
    session.add(
        EvaluationRun(
            run_key="old-protocol-evaluation",
            dataset_snapshot_id=snapshot.id,
            protocol_version="walk-forward-sequential-v1",
            seed=42,
            status="completed",
            payload={
                "candidate_version_key": "old-protocol-candidate",
                "validation_start_time_utc": NOW.isoformat(),
                "final_holdout_bars_reserved": 2,
                "predictions_frozen": 3,
                "scored_steps": 3,
                "run_metadata": {"research_cutoff_utc": NOW.isoformat()},
                "passed": True,
                "final_holdout_accessed": False,
            },
        )
    )
    session.flush()

    with pytest.raises(ResearchArtifactError, match="current walk-forward protocol"):
        service.record_validation(
            session,
            version_key="old-protocol-candidate",
            evaluation_run_key="old-protocol-evaluation",
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()


def test_agent9_requires_a_reserved_final_holdout_for_validation() -> None:
    engine, session = _db()
    snapshot = _snapshot(session, "research-no-holdout-snapshot")
    service = ResearchArtifactService()
    service.create_investigation(
        session,
        version_key="no-holdout-candidate",
        artifact_kind="strategy",
        spec=_spec(snapshot.snapshot_sha256),
        now_utc=NOW,
    )
    service.transition(
        session,
        version_key="no-holdout-candidate",
        target=ResearchStatus.CANDIDATE,
        now_utc=NOW,
        reason="candidate ready",
    )
    session.add(
        EvaluationRun(
            run_key="no-holdout-evaluation",
            dataset_snapshot_id=snapshot.id,
            protocol_version="walk-forward-sequential-v2",
            seed=42,
            status="completed",
            payload={
                "candidate_version_key": "no-holdout-candidate",
                "validation_start_time_utc": NOW.isoformat(),
                "final_holdout_bars_reserved": 0,
                "predictions_frozen": 3,
                "scored_steps": 3,
                "run_metadata": {"research_cutoff_utc": NOW.isoformat()},
                "passed": True,
                "final_holdout_accessed": False,
            },
        )
    )
    session.flush()

    with pytest.raises(ResearchArtifactError, match="reserve a final holdout"):
        service.record_validation(
            session,
            version_key="no-holdout-candidate",
            evaluation_run_key="no-holdout-evaluation",
            now_utc=NOW,
        )
    session.rollback()
    engine.dispose()
