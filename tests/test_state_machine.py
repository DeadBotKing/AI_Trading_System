"""FSM transition and checkpoint consistency tests."""

import pytest
from app.domain.enums import CheckpointEvent, CycleState
from app.orchestration.state_machine import (
    CheckpointConflict,
    CycleStateMachine,
    InMemoryCheckpointStore,
    InvalidTransition,
)


def test_start_persists_initial_transition() -> None:
    store = InMemoryCheckpointStore()
    checkpoint = CycleStateMachine(store).start("cycle-001")
    assert checkpoint.state is CycleState.DATA_CHECK
    assert checkpoint.version == 0
    assert store.load("cycle-001") == checkpoint


def test_invalid_transition_is_rejected() -> None:
    machine = CycleStateMachine(InMemoryCheckpointStore())
    cp = machine.start("cycle-002")
    with pytest.raises(InvalidTransition):
        machine.transition(cp, CycleState.SUBMITTED, CheckpointEvent.ORDER_SUBMITTED)


def test_wrong_event_is_rejected() -> None:
    machine = CycleStateMachine(InMemoryCheckpointStore())
    cp = machine.start("cycle-003")
    with pytest.raises(InvalidTransition):
        machine.transition(cp, CycleState.ANALYSIS, CheckpointEvent.FORECAST_COMPLETED)


def test_stale_checkpoint_cannot_overwrite_newer_state() -> None:
    machine = CycleStateMachine(InMemoryCheckpointStore())
    first = machine.start("cycle-004")
    machine.transition(first, CycleState.ANALYSIS, CheckpointEvent.DATA_ACCEPTED)
    with pytest.raises(CheckpointConflict):
        machine.transition(first, CycleState.ANALYSIS, CheckpointEvent.DATA_ACCEPTED)


def test_cycle_can_abort_no_trade() -> None:
    store = InMemoryCheckpointStore()
    machine = CycleStateMachine(store)
    cp = machine.start("cycle-005")
    aborted = machine.transition(
        cp, CycleState.ABORTED_NO_TRADE, CheckpointEvent.NO_TRADE, reason="invalid market data"
    )
    assert aborted.state is CycleState.ABORTED_NO_TRADE
