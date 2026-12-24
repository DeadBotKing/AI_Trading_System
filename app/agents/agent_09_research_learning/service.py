"""Agent 9 research registry: immutable candidates and human-gated promotion."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.models import AuditEvent, DatasetSnapshot, EvaluationRun, ResearchArtifact
from app.data.snapshots import SnapshotService
from app.domain.hashing import canonical_payload_sha256


class ResearchStatus(StrEnum):
    INVESTIGATING = "INVESTIGATING"
    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    DEPRECATED = "DEPRECATED"


class ResearchCandidateSpec(BaseModel):
    """Evidence-bearing proposal; it cannot change active runtime configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(min_length=3, max_length=200)
    hypothesis: str = Field(min_length=20, max_length=4000)
    method: str = Field(min_length=3, max_length=200)
    sources: tuple[str, ...] = Field(min_length=1, max_length=30)
    assumptions: tuple[str, ...] = Field(min_length=1, max_length=30)
    instrument_scope: tuple[str, ...] = Field(min_length=1, max_length=20)
    timeframe_scope: tuple[str, ...] = Field(min_length=1, max_length=12)
    market_regimes: tuple[str, ...] = Field(default=(), max_length=12)
    parameters: dict[str, Any] = Field(default_factory=dict)
    dataset_snapshot_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    research_cutoff_utc: datetime
    limitations: tuple[str, ...] = Field(min_length=1, max_length=40)
    implementation_reference: str | None = Field(default=None, max_length=512)
    research_model_version: str = Field(default="unspecified", min_length=1, max_length=128)
    evidence_spans: tuple[str, ...] = Field(default=(), max_length=30)
    trade_review_keys: tuple[str, ...] = Field(default=(), max_length=100)

    @field_validator("research_cutoff_utc")
    @classmethod
    def research_cutoff_is_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("research_cutoff_utc must be UTC-aware")
        return value

    @field_validator(
        "sources",
        "assumptions",
        "instrument_scope",
        "timeframe_scope",
        "limitations",
        "evidence_spans",
        "trade_review_keys",
    )
    @classmethod
    def reject_blank_items(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value.strip() for value in values):
            raise ValueError("list entries must not be blank")
        return values


class ResearchArtifactError(ValueError):
    """Research artifact is invalid or its lifecycle transition is not permitted."""


_ALLOWED_TRANSITIONS: dict[ResearchStatus, frozenset[ResearchStatus]] = {
    ResearchStatus.INVESTIGATING: frozenset(
        {ResearchStatus.CANDIDATE, ResearchStatus.REJECTED, ResearchStatus.DEPRECATED}
    ),
    ResearchStatus.CANDIDATE: frozenset(
        {ResearchStatus.VALIDATED, ResearchStatus.REJECTED, ResearchStatus.DEPRECATED}
    ),
    ResearchStatus.VALIDATED: frozenset({ResearchStatus.DEPRECATED}),
    ResearchStatus.REJECTED: frozenset({ResearchStatus.DEPRECATED}),
    ResearchStatus.DEPRECATED: frozenset(),
}


def _require_utc(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
        raise ValueError("timestamp must be UTC-aware")


def _parse_utc_iso(value: Any, *, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ResearchArtifactError(f"{field_name} must be an ISO-8601 UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        _require_utc(parsed)
    except ValueError as exc:
        raise ResearchArtifactError(
            f"{field_name} must be an ISO-8601 UTC timestamp"
        ) from exc
    return parsed


class ResearchArtifactService:
    """Persist research candidates without writing to active strategy/model settings."""

    @staticmethod
    def verify_artifact(row: ResearchArtifact) -> bool:
        candidate = row.payload.get("candidate")
        if not isinstance(candidate, dict):
            return False
        return canonical_payload_sha256(candidate) == row.artifact_sha256

    @staticmethod
    def candidate_spec(row: ResearchArtifact) -> ResearchCandidateSpec:
        if not ResearchArtifactService.verify_artifact(row):
            raise ResearchArtifactError("research artifact content hash verification failed")
        return ResearchCandidateSpec.model_validate(row.payload["candidate"])

    def create_investigation(
        self,
        session: Session,
        *,
        version_key: str,
        artifact_kind: str,
        spec: ResearchCandidateSpec,
        now_utc: datetime,
        parent_version_key: str | None = None,
    ) -> ResearchArtifact:
        _require_utc(now_utc)
        if not version_key.strip() or len(version_key) > 160:
            raise ResearchArtifactError("version_key must contain 1..160 characters")
        if not artifact_kind.strip() or len(artifact_kind) > 24:
            raise ResearchArtifactError("artifact_kind must contain 1..24 characters")
        snapshot = session.scalar(
            select(DatasetSnapshot).where(
                DatasetSnapshot.snapshot_sha256 == spec.dataset_snapshot_sha256
            )
        )
        if snapshot is None or not SnapshotService.verify(snapshot):
            raise ResearchArtifactError(
                "candidate must reference an existing, verified dataset snapshot"
            )
        snapshot_as_of = snapshot.as_of_utc
        if snapshot_as_of.tzinfo is None:
            snapshot_as_of = snapshot_as_of.replace(tzinfo=UTC)
        else:
            snapshot_as_of = snapshot_as_of.astimezone(UTC)
        if spec.research_cutoff_utc > snapshot_as_of:
            raise ResearchArtifactError(
                "research cutoff must not be after the candidate dataset snapshot"
            )
        candidate_payload = spec.model_dump(mode="json")
        digest = canonical_payload_sha256(candidate_payload)
        payload = {"candidate": candidate_payload, "lifecycle": {}}
        existing = session.scalar(
            select(ResearchArtifact).where(ResearchArtifact.version_key == version_key)
        )
        if existing is not None:
            if (
                not self.verify_artifact(existing)
                or existing.artifact_sha256 != digest
                or existing.artifact_kind != artifact_kind
            ):
                raise ResearchArtifactError("version_key already identifies different content")
            return existing
        if parent_version_key is not None:
            parent = session.scalar(
                select(ResearchArtifact).where(ResearchArtifact.version_key == parent_version_key)
            )
            if parent is None or not self.verify_artifact(parent):
                raise ResearchArtifactError("parent research version is missing or corrupted")
        row = ResearchArtifact(
            artifact_kind=artifact_kind,
            version_key=version_key,
            artifact_sha256=digest,
            parent_version_key=parent_version_key,
            status=ResearchStatus.INVESTIGATING.value,
            payload=payload,
            created_at_utc=now_utc,
        )
        session.add(row)
        session.flush()
        return row

    def transition(
        self,
        session: Session,
        *,
        version_key: str,
        target: ResearchStatus,
        now_utc: datetime,
        reason: str,
    ) -> ResearchArtifact:
        _require_utc(now_utc)
        if not reason.strip():
            raise ResearchArtifactError("a transition reason is required")
        row = session.scalar(
            select(ResearchArtifact)
            .where(ResearchArtifact.version_key == version_key)
            .with_for_update()
        )
        if row is None:
            raise ResearchArtifactError("research artifact was not found")
        if not self.verify_artifact(row):
            raise ResearchArtifactError("research artifact content hash verification failed")
        current = ResearchStatus(row.status)
        if target not in _ALLOWED_TRANSITIONS[current]:
            raise ResearchArtifactError(
                f"transition {current.value}->{target.value} is not permitted"
            )
        if target is ResearchStatus.VALIDATED:
            raise ResearchArtifactError(
                "VALIDATED requires record_validation with a completed Agent 10 run"
            )
        row.status = target.value
        row.payload = {
            **row.payload,
            "lifecycle": {
                **row.payload.get("lifecycle", {}),
                "last_transition_reason": reason,
                "last_transition_at_utc": now_utc.isoformat(),
            },
        }
        session.add(
            AuditEvent(
                actor="agent_09_research_learning",
                event_type=f"RESEARCH_STATUS_{target.value}",
                correlation_id=None,
                occurred_at_utc=now_utc,
                payload={
                    "version_key": version_key,
                    "from": current.value,
                    "to": target.value,
                    "reason": reason,
                },
            )
        )
        session.flush()
        return row

    def record_validation(
        self,
        session: Session,
        *,
        version_key: str,
        evaluation_run_key: str,
        now_utc: datetime,
        human_approval_required: bool = True,
    ) -> ResearchArtifact:
        _require_utc(now_utc)
        row = session.scalar(
            select(ResearchArtifact)
            .where(ResearchArtifact.version_key == version_key)
            .with_for_update()
        )
        if row is None:
            raise ResearchArtifactError("research artifact was not found")
        if not self.verify_artifact(row):
            raise ResearchArtifactError("research artifact content hash verification failed")
        if ResearchStatus(row.status) is not ResearchStatus.CANDIDATE:
            raise ResearchArtifactError("only CANDIDATE artifacts can be validated")
        run = session.scalar(
            select(EvaluationRun).where(EvaluationRun.run_key == evaluation_run_key)
        )
        if run is None or run.status != "completed":
            raise ResearchArtifactError("a completed Agent 10 evaluation is required")
        candidate = self.candidate_spec(row)
        candidate_snapshot_hash = candidate.dataset_snapshot_sha256
        run_snapshot = session.get(DatasetSnapshot, run.dataset_snapshot_id)
        if (
            run_snapshot is None
            or not SnapshotService.verify(run_snapshot)
            or run_snapshot.snapshot_sha256 != candidate_snapshot_hash
        ):
            raise ResearchArtifactError(
                "evaluation run must use the candidate's exact verified dataset snapshot"
            )
        run_payload = run.payload
        if run_payload.get("candidate_version_key") != version_key:
            raise ResearchArtifactError("evaluation run does not belong to this candidate")
        if run.protocol_version != "walk-forward-sequential-v2":
            raise ResearchArtifactError(
                "candidate validation requires the current walk-forward protocol"
            )
        run_metadata = run_payload.get("run_metadata")
        if not isinstance(run_metadata, dict):
            raise ResearchArtifactError("evaluation run is missing candidate research metadata")
        run_cutoff = _parse_utc_iso(
            run_metadata.get("research_cutoff_utc"),
            field_name="research_cutoff_utc",
        )
        if run_cutoff != candidate.research_cutoff_utc:
            raise ResearchArtifactError("evaluation run research cutoff does not match candidate")
        validation_start = _parse_utc_iso(
            run_payload.get("validation_start_time_utc"),
            field_name="validation_start_time_utc",
        )
        if validation_start < run_cutoff:
            raise ResearchArtifactError("validation starts before the candidate research cutoff")
        holdout_bars = run_payload.get("final_holdout_bars_reserved")
        if not isinstance(holdout_bars, int) or isinstance(holdout_bars, bool) or holdout_bars < 1:
            raise ResearchArtifactError("candidate validation must reserve a final holdout")
        predictions_frozen = run_payload.get("predictions_frozen")
        scored_steps = run_payload.get("scored_steps")
        if (
            not isinstance(predictions_frozen, int)
            or isinstance(predictions_frozen, bool)
            or predictions_frozen < 1
            or not isinstance(scored_steps, int)
            or isinstance(scored_steps, bool)
            or scored_steps < 1
        ):
            raise ResearchArtifactError(
                "candidate validation requires frozen and scored predictions"
            )
        if run_payload.get("passed") is not True:
            raise ResearchArtifactError("candidate did not pass its declared evaluation gates")
        if run_payload.get("final_holdout_accessed") is not False:
            raise ResearchArtifactError("candidate evaluation violated final holdout isolation")
        row.status = ResearchStatus.VALIDATED.value
        row.payload = {
            **row.payload,
            "validation": {
                "evaluation_run_key": evaluation_run_key,
                "validated_at_utc": now_utc.isoformat(),
                "human_approval_required_for_promotion": human_approval_required,
            },
        }
        session.add(
            AuditEvent(
                actor="agent_09_research_learning",
                event_type="RESEARCH_CANDIDATE_VALIDATED",
                correlation_id=None,
                occurred_at_utc=now_utc,
                payload={"version_key": version_key, "evaluation_run_key": evaluation_run_key},
            )
        )
        session.flush()
        return row

    def record_human_promotion_approval(
        self,
        session: Session,
        *,
        version_key: str,
        human_actor: str,
        now_utc: datetime,
        approval_reference: str,
    ) -> None:
        """Record explicit approval; deliberately does not activate or deploy anything."""
        _require_utc(now_utc)
        if not human_actor.strip() or not approval_reference.strip():
            raise ResearchArtifactError("human actor and approval reference are required")
        row = session.scalar(
            select(ResearchArtifact)
            .where(ResearchArtifact.version_key == version_key)
            .with_for_update()
        )
        if row is None or not self.verify_artifact(row):
            raise ResearchArtifactError("research artifact is missing or corrupted")
        if ResearchStatus(row.status) is not ResearchStatus.VALIDATED:
            raise ResearchArtifactError("only a VALIDATED candidate can receive approval")
        if row.payload.get("promotion_approval") is not None:
            raise ResearchArtifactError("promotion approval is already recorded")
        row.payload = {
            **row.payload,
            "promotion_approval": {
                "human_actor": human_actor,
                "approval_reference": approval_reference,
                "approved_at_utc": now_utc.isoformat(),
                "note": "approval recorded only; active runtime configuration unchanged",
                "runtime_mutated": False,
            },
        }
        session.add(
            AuditEvent(
                actor=human_actor,
                event_type="RESEARCH_CANDIDATE_PROMOTION_APPROVED",
                correlation_id=None,
                occurred_at_utc=now_utc,
                payload={
                    "version_key": version_key,
                    "approval_reference": approval_reference,
                    "runtime_mutated": False,
                },
            )
        )
        session.flush()
