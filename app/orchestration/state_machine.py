"""Deterministic FSM with versioned checkpoints and optimistic concurrency."""

from datetime import UTC, datetime
from threading import RLock
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import CheckpointEvent, CycleState


class InvalidTransition(ValueError):
    """Transition is not part of the approved cycle graph."""


class CheckpointConflict(RuntimeError):
    """Checkpoint is stale or a concurrent writer won."""


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    correlation_id: str = Field(min_length=1, max_length=128)
    state: CycleState
    version: int = Field(ge=0)
    last_event: CheckpointEvent
    updated_at_utc: datetime
    reason: str | None = None

    @classmethod
    def initial(cls, correlation_id: str) -> "Checkpoint":
        return cls(
            correlation_id=correlation_id,
            state=CycleState.IDLE,
            version=0,
            last_event=CheckpointEvent.START_CYCLE,
            updated_at_utc=datetime.now(UTC),
        )


class CheckpointStore(Protocol):
    """Storage port; durable PostgreSQL adapter is part of M2."""

    def load(self, correlation_id: str) -> Checkpoint | None: ...
    def save(self, checkpoint: Checkpoint, expected_version: int) -> None: ...


class InMemoryCheckpointStore:
    """Unit-test adapter only; not production persistence."""

    def __init__(self) -> None:
        self._items: dict[str, Checkpoint] = {}
        self._lock = RLock()

    def load(self, correlation_id: str) -> Checkpoint | None:
        with self._lock:
            return self._items.get(correlation_id)

    def save(self, checkpoint: Checkpoint, expected_version: int) -> None:
        with self._lock:
            current = self._items.get(checkpoint.correlation_id)
            actual = current.version if current is not None else -1
            if actual != expected_version or checkpoint.version != expected_version + 1:
                raise CheckpointConflict("checkpoint version conflict")
            self._items[checkpoint.correlation_id] = checkpoint


_ALLOWED: dict[CycleState, dict[CycleState, CheckpointEvent]] = {
    CycleState.IDLE: {
        CycleState.DATA_CHECK: CheckpointEvent.START_CYCLE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.DATA_CHECK: {
        CycleState.ANALYSIS: CheckpointEvent.DATA_ACCEPTED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.ANALYSIS: {
        CycleState.FORECAST: CheckpointEvent.ANALYSIS_COMPLETED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.FORECAST: {
        CycleState.DECISION: CheckpointEvent.FORECAST_COMPLETED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.DECISION: {
        CycleState.SUPERVISOR_REVIEW: CheckpointEvent.DECISION_RECORDED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.SUPERVISOR_REVIEW: {
        CycleState.RISK_CHECK: CheckpointEvent.SUPERVISOR_REVIEWED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.RISK_CHECK: {
        CycleState.EXECUTION_CHECK: CheckpointEvent.RISK_APPROVED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.EXECUTION_CHECK: {
        CycleState.SUBMITTED: CheckpointEvent.ORDER_SUBMITTED,
        CycleState.ABORTED_NO_TRADE: CheckpointEvent.NO_TRADE,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.SUBMITTED: {
        CycleState.RECONCILIATION: CheckpointEvent.ORDER_SUBMITTED,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
    CycleState.RECONCILIATION: {
        CycleState.COMPLETE: CheckpointEvent.RECONCILED,
        CycleState.HALTED: CheckpointEvent.SAFETY_HALT,
    },
}


class CycleStateMachine:
    def __init__(self, store: CheckpointStore) -> None:
        self._store = store

    def start(self, correlation_id: str) -> Checkpoint:
        if self._store.load(correlation_id) is not None:
            raise CheckpointConflict("cycle correlation_id already exists")
        checkpoint = Checkpoint(
            correlation_id=correlation_id,
            state=CycleState.DATA_CHECK,
            version=0,
            last_event=CheckpointEvent.START_CYCLE,
            updated_at_utc=datetime.now(UTC),
        )
        self._store.save(checkpoint, expected_version=-1)
        return checkpoint

    def transition(
        self,
        current: Checkpoint,
        target: CycleState,
        event: CheckpointEvent,
        *,
        expected_version: int | None = None,
        reason: str | None = None,
    ) -> Checkpoint:
        required = _ALLOWED.get(current.state, {}).get(target)
        if required is None or required is not event:
            raise InvalidTransition(f"transition {current.state} -> {target} is not permitted")
        expected = current.version if expected_version is None else expected_version
        if expected != current.version:
            raise CheckpointConflict("expected_version does not match supplied checkpoint")
        latest = self._store.load(current.correlation_id)
        latest_version = latest.version if latest is not None else -1
        if latest_version != expected:
            raise CheckpointConflict("stored checkpoint is stale; reload before transition")
        updated = Checkpoint(
            correlation_id=current.correlation_id,
            state=target,
            version=current.version + 1,
            last_event=event,
            updated_at_utc=datetime.now(UTC),
            reason=reason,
        )
        self._store.save(updated, expected_version=expected)
        return updated
