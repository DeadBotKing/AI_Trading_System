"""Tests for Agent 10 sequential prediction freeze and holdout isolation."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_10_testing_evaluation.simulation import (
    BarExecutionSimulator,
    ExecutionCostModel,
)
from app.agents.agent_10_testing_evaluation.walk_forward import (
    BarObservation,
    EvaluationProtocolError,
    WalkForwardEvaluator,
)
from app.data.models import Base, EvaluationRun, FrozenPrediction, MarketRecord
from app.data.snapshots import SnapshotService
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

START = datetime(2026, 1, 1, tzinfo=UTC)


def _observations(count: int = 12) -> tuple[BarObservation, ...]:
    bars: list[BarObservation] = []
    for index in range(count):
        event = START + timedelta(minutes=15 * index)
        record = MarketRecord(
            record_key=f"fixture:EURUSD:M15:{index}",
            revision_no=1,
            record_kind="bar",
            instrument="EURUSD",
            timeframe="M15",
            event_time_utc=event,
            available_at_utc=event + timedelta(seconds=2),
            open=Decimal("1.1000") + Decimal(index) / Decimal("10000"),
            high=Decimal("1.1010") + Decimal(index) / Decimal("10000"),
            low=Decimal("1.0990") + Decimal(index) / Decimal("10000"),
            close=Decimal("1.1005") + Decimal(index) / Decimal("10000"),
            volume=Decimal("0"),
            tick_volume=100,
            spread_points=2,
            source="fixture",
            quality_flags=[],
            source_metadata={"bar_status": "closed"},
        )
        bars.append(BarObservation.from_market_record(record))
    return tuple(bars)


def _session_factory():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)


def test_walk_forward_freezes_before_scoring_and_never_uses_final_holdout() -> None:
    engine, sessions = _session_factory()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="walk-forward-fixture",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in _observations()],
        )
        snapshot_id = snapshot.id
    predictor_seen: list[datetime] = []
    scorer_seen: list[datetime] = []

    def predictor(history, as_of_utc):
        assert len(history) >= 3
        assert as_of_utc > history[-1].event_time_utc
        assert history[-1].available_at_utc <= as_of_utc
        predictor_seen.append(as_of_utc)
        return {"predicted_close": str(history[-1].close + Decimal("0.0001"))}

    def scorer(prediction, actual):
        scorer_seen.append(actual.event_time_utc)
        return {
            "passed": Decimal(prediction["predicted_close"]) <= actual.high,
            "absolute_error": abs(Decimal(prediction["predicted_close"]) - actual.close),
        }

    result = WalkForwardEvaluator(sessions).run(
        run_key="wf-fixture-001",
        snapshot_id=snapshot_id,
        observations=_observations(),
        predictor=predictor,
        scorer=scorer,
        as_of_start_index=3,
        final_holdout_bars=2,
        seed=42,
    )
    assert result.status == "completed"
    assert result.final_holdout_accessed is False
    assert result.predictions_frozen == 7
    assert result.scored_steps == 7
    assert len(predictor_seen) == len(scorer_seen) == 7
    with sessions() as session:
        run = session.scalar(select(EvaluationRun).where(EvaluationRun.run_key == "wf-fixture-001"))
        freezes = session.scalars(select(FrozenPrediction)).all()
        assert run is not None and run.payload["final_holdout_accessed"] is False
        assert len(freezes) == 7
    engine.dispose()


def test_walk_forward_rejects_unsorted_or_duplicate_time_bars() -> None:
    engine, sessions = _session_factory()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-invalid-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={},
            members=[bar.snapshot_member() for bar in _observations()],
        )
        snapshot_id = snapshot.id
    bars = list(_observations())
    bars[4], bars[5] = bars[5], bars[4]
    with pytest.raises(EvaluationProtocolError, match="strictly chronological"):
        WalkForwardEvaluator(sessions).run(
            run_key="wf-invalid",
            snapshot_id=snapshot_id,
            observations=bars,
            predictor=lambda history, as_of: {"x": 1},
            scorer=lambda prediction, actual: {"passed": True},
            as_of_start_index=3,
            final_holdout_bars=2,
            seed=1,
        )
    engine.dispose()


def test_walk_forward_marks_run_failed_if_prediction_or_scoring_raises() -> None:
    engine, sessions = _session_factory()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-failure-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={},
            members=[bar.snapshot_member() for bar in _observations()],
        )
        snapshot_id = snapshot.id

    def broken(history, as_of):
        raise RuntimeError("fixture failure")

    with pytest.raises(RuntimeError, match="fixture failure"):
        WalkForwardEvaluator(sessions).run(
            run_key="wf-failure",
            snapshot_id=snapshot_id,
            observations=_observations(),
            predictor=broken,
            scorer=lambda prediction, actual: {"passed": True},
            as_of_start_index=3,
            final_holdout_bars=2,
            seed=7,
        )
    with sessions() as session:
        row = session.scalar(select(EvaluationRun).where(EvaluationRun.run_key == "wf-failure"))
        assert row is not None and row.status == "failed"
        assert row.payload["final_holdout_accessed"] is False
    engine.dispose()


def test_walk_forward_integrates_simulator_and_persists_cost_metrics() -> None:
    engine, sessions = _session_factory()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-simulator-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in _observations()],
        )
        snapshot_id = snapshot.id

    simulator = BarExecutionSimulator(
        instrument="EURUSD",
        timeframe="M15",
        initial_balance=Decimal("10000"),
        cost_model=ExecutionCostModel(
            tick_size=Decimal("0.0001"),
            tick_value_per_lot=Decimal("10"),
            point_size=Decimal("0.0001"),
            commission_per_lot_round_turn=Decimal("7"),
            slippage_points_per_side=Decimal("1"),
            margin_per_lot=Decimal("1000"),
            volume_min=Decimal("0.01"),
            volume_max=Decimal("10"),
            volume_step=Decimal("0.01"),
            max_spread_points=3,
            default_spread_points=2,
            max_entry_deviation_ticks=Decimal("2"),
            max_risk_per_trade_fraction=Decimal("0.02"),
            minimum_closed_trades=1,
            minimum_profit_factor=Decimal("1"),
        ),
    )

    def predictor(history, as_of_utc):
        return {
            "action": "BUY",
            "entry_price": str(history[-1].close - Decimal("0.0002")),
            "stop_loss": str(history[-1].close - Decimal("0.0017")),
            "take_profit": str(history[-1].close - Decimal("0.0002") + Decimal("0.0005")),
            "volume": "0.1",
            "expires_at_utc": (START + timedelta(days=1)).isoformat(),
        }

    result = WalkForwardEvaluator(sessions).run(
        run_key="wf-simulator-001",
        snapshot_id=snapshot_id,
        observations=_observations(),
        predictor=predictor,
        scorer=simulator,
        as_of_start_index=3,
        final_holdout_bars=2,
        seed=17,
    )

    assert result.final_holdout_accessed is False
    assert result.metrics["trading_simulation"]["closed_trades"] == 7
    assert result.metrics["trading_simulation"]["rejected_opportunities"] == 0
    assert result.metrics["trading_simulation"]["cost_model"]["max_spread_points"] == 3
    assert result.metrics["trading_simulation"]["cost_model"]["tick_size"] == "0.0001"
    with sessions() as session:
        statement = select(EvaluationRun).where(EvaluationRun.run_key == "wf-simulator-001")
        run = session.scalar(statement)
        assert run is not None
        assert run.payload["passed"] is True
        assert run.payload["final_holdout_accessed"] is False
    engine.dispose()


def test_walk_forward_rejects_snapshot_missing_source_bar_members() -> None:
    engine, sessions = _session_factory()
    observations = _observations()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-incomplete-manifest",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[],
        )
        snapshot_id = snapshot.id
    with pytest.raises(EvaluationProtocolError, match="does not contain every source bar"):
        WalkForwardEvaluator(sessions).run(
            run_key="wf-incomplete-manifest-run",
            snapshot_id=snapshot_id,
            observations=observations,
            predictor=lambda history, as_of: {"x": 1},
            scorer=lambda prediction, actual: {"passed": True},
            as_of_start_index=3,
            final_holdout_bars=2,
            seed=2,
        )
    engine.dispose()


def test_bar_observation_from_market_record_supports_candle_close_replay() -> None:
    event = START
    record = MarketRecord(
        record_key="fixture:replay-bar",
        revision_no=1,
        record_kind="bar",
        instrument="EURUSD",
        timeframe="M15",
        event_time_utc=event,
        available_at_utc=event + timedelta(days=30),
        open=Decimal("1.1000"),
        high=Decimal("1.1010"),
        low=Decimal("1.0990"),
        close=Decimal("1.1005"),
        volume=Decimal("0"),
        tick_volume=100,
        spread_points=2,
        source="fixture",
        quality_flags=[],
        source_metadata={"bar_status": "closed"},
    )
    bar = BarObservation.from_market_record(
        record,
        availability_mode="bar_close_replay",
        replay_delay=timedelta(seconds=3),
    )
    assert bar.available_at_utc == event + timedelta(minutes=15, seconds=3)
    assert bar.source_record_id == "fixture:replay-bar#r1"


def test_walk_forward_uses_only_history_available_at_target_open() -> None:
    from dataclasses import replace

    engine, sessions = _session_factory()
    replay_bars = tuple(
        replace(
            bar,
            available_at_utc=bar.event_time_utc + timedelta(minutes=15, seconds=2),
        )
        for bar in _observations()
    )
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-replay-availability-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in replay_bars],
        )
        snapshot_id = snapshot.id

    prediction_times: list[datetime] = []

    def predictor(history, as_of_utc):
        assert as_of_utc > history[-1].event_time_utc
        assert all(bar.available_at_utc <= as_of_utc for bar in history)
        prediction_times.append(as_of_utc)
        return {"prediction_as_of_utc": as_of_utc.isoformat()}

    def scorer(prediction, actual):
        prediction_time = datetime.fromisoformat(prediction["prediction_as_of_utc"])
        assert actual.event_time_utc == prediction_time
        assert actual.available_at_utc > prediction_time
        return {"passed": True}

    result = WalkForwardEvaluator(sessions).run(
        run_key="wf-replay-availability-001",
        snapshot_id=snapshot_id,
        observations=replay_bars,
        predictor=predictor,
        scorer=scorer,
        as_of_start_index=3,
        final_holdout_bars=2,
        seed=11,
    )
    assert result.status == "completed"
    assert result.predictions_frozen == 7
    assert len(prediction_times) == 7
    engine.dispose()


def test_walk_forward_rejects_target_already_available_at_prediction_time() -> None:
    from dataclasses import replace

    engine, sessions = _session_factory()
    bars = list(_observations())
    bars[3] = replace(bars[3], available_at_utc=bars[3].event_time_utc)
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-target-already-available-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in bars],
        )
        snapshot_id = snapshot.id

    with pytest.raises(EvaluationProtocolError, match="target bar was already available"):
        WalkForwardEvaluator(sessions).run(
            run_key="wf-target-already-available",
            snapshot_id=snapshot_id,
            observations=bars,
            predictor=lambda history, as_of: {"x": 1},
            scorer=lambda prediction, actual: {"passed": True},
            as_of_start_index=3,
            final_holdout_bars=2,
            seed=12,
        )
    engine.dispose()


def test_walk_forward_rejects_unclassified_source_bar() -> None:
    record = MarketRecord(
        record_key="fixture:unclassified-bar",
        revision_no=1,
        record_kind="bar",
        instrument="EURUSD",
        timeframe="M15",
        event_time_utc=START,
        available_at_utc=START + timedelta(minutes=15),
        open=Decimal("1.1000"),
        high=Decimal("1.1010"),
        low=Decimal("1.0990"),
        close=Decimal("1.1005"),
        volume=Decimal("0"),
        tick_volume=100,
        spread_points=2,
        source="legacy-fixture",
        quality_flags=[],
        source_metadata={},
    )
    with pytest.raises(ValueError, match="explicitly marked closed"):
        BarObservation.from_market_record(record)

def test_walk_forward_binds_candidate_research_cutoff_to_validation_start() -> None:
    engine, sessions = _session_factory()
    bars = _observations()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-candidate-cutoff-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in bars],
        )
        snapshot_id = snapshot.id
    cutoff = bars[3].event_time_utc

    result = WalkForwardEvaluator(sessions).run(
        run_key="wf-candidate-cutoff-valid",
        snapshot_id=snapshot_id,
        observations=bars,
        predictor=lambda history, as_of: {"decision": "NO_TRADE"},
        scorer=lambda prediction, actual: {"passed": True},
        as_of_start_index=3,
        final_holdout_bars=2,
        seed=17,
        candidate_version_key="research-candidate-cutoff",
        run_metadata={"research_cutoff_utc": cutoff.isoformat()},
    )

    assert result.status == "completed"
    with sessions() as session:
        evaluation = session.scalar(
            select(EvaluationRun).where(EvaluationRun.run_key == "wf-candidate-cutoff-valid")
        )
        assert evaluation is not None
        assert evaluation.payload["validation_start_time_utc"] == cutoff.isoformat()
        assert evaluation.payload["run_metadata"]["research_cutoff_utc"] == cutoff.isoformat()
    engine.dispose()


def test_walk_forward_rejects_candidate_research_cutoff_after_validation_start() -> None:
    engine, sessions = _session_factory()
    bars = _observations()
    with sessions.begin() as session:
        snapshot = SnapshotService(session).create(
            snapshot_key="wf-candidate-cutoff-late-snapshot",
            as_of_utc=START + timedelta(days=1),
            query_spec={"instrument": "EURUSD", "timeframe": "M15"},
            members=[bar.snapshot_member() for bar in bars],
        )
        snapshot_id = snapshot.id
    cutoff = bars[3].event_time_utc + timedelta(seconds=1)

    with pytest.raises(EvaluationProtocolError, match="research cutoff must not be after"):
        WalkForwardEvaluator(sessions).run(
            run_key="wf-candidate-cutoff-invalid",
            snapshot_id=snapshot_id,
            observations=bars,
            predictor=lambda history, as_of: {"decision": "NO_TRADE"},
            scorer=lambda prediction, actual: {"passed": True},
            as_of_start_index=3,
            final_holdout_bars=2,
            seed=18,
            candidate_version_key="research-candidate-cutoff",
            run_metadata={"research_cutoff_utc": cutoff.isoformat()},
        )
    engine.dispose()

