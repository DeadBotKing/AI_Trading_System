"""Persistence adapter contract tests for the M1 checkpoint port."""
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.data.checkpoint_store import PostgresCheckpointStore
from app.data.models import Base
from app.domain.enums import CheckpointEvent, CycleState
from app.orchestration.state_machine import CycleStateMachine

def test_sqlalchemy_checkpoint_store_supports_cas_transitions() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        machine = CycleStateMachine(PostgresCheckpointStore(session))
        initial = machine.start("persisted-cycle")
        assert initial.version == 0
        updated = machine.transition(initial, CycleState.ANALYSIS, CheckpointEvent.DATA_ACCEPTED)
        assert updated.version == 1
        assert PostgresCheckpointStore(session).load("persisted-cycle") == updated
