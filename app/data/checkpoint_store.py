"""PostgreSQL-backed implementation of the M1 checkpoint storage port."""

from datetime import UTC

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models import CycleCheckpointRecord
from app.orchestration.state_machine import Checkpoint, CheckpointConflict, CheckpointStore


class PostgresCheckpointStore(CheckpointStore):
    def __init__(self, session: Session) -> None:
        self._session = session

    def load(self, correlation_id: str) -> Checkpoint | None:
        row = self._session.get(CycleCheckpointRecord, correlation_id)
        if row is None:
            return None
        return Checkpoint(
            correlation_id=row.correlation_id,
            state=row.state,
            version=row.version,
            last_event=row.last_event,
            updated_at_utc=row.updated_at_utc,
            reason=row.reason,
        )

    def save(self, checkpoint: Checkpoint, expected_version: int) -> None:
        values = {
            "state": checkpoint.state.value,
            "version": checkpoint.version,
            "last_event": checkpoint.last_event.value,
            "updated_at_utc": checkpoint.updated_at_utc.astimezone(UTC),
            "reason": checkpoint.reason,
        }
        if expected_version == -1:
            try:
                with self._session.begin_nested():
                    self._session.add(
                        CycleCheckpointRecord(correlation_id=checkpoint.correlation_id, **values)
                    )
                    self._session.flush()
            except IntegrityError as exc:
                raise CheckpointConflict("checkpoint already exists") from exc
            return
        result = self._session.execute(
            update(CycleCheckpointRecord)
            .where(
                CycleCheckpointRecord.correlation_id == checkpoint.correlation_id,
                CycleCheckpointRecord.version == expected_version,
            )
            .values(**values)
        )
        if result.rowcount != 1:
            raise CheckpointConflict("checkpoint compare-and-swap failed")
