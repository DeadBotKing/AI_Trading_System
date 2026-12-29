"""Deterministic in-process scheduler tests."""

from datetime import UTC, datetime, timedelta

import pytest
from app.data.models import Base, DurableJob
from app.data.repositories import DurableJobRepository
from app.orchestration.scheduler import InProcessScheduler, IntervalSchedule
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


def test_scheduler_coalesces_missed_intervals_and_is_idempotent() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    first_run = datetime(2026, 1, 1, tzinfo=UTC)
    with Session(engine) as session:
        scheduler = InProcessScheduler(DurableJobRepository(session))
        scheduler.register_interval(
            IntervalSchedule(
                schedule_id="market-refresh",
                job_type="market.refresh",
                interval=timedelta(minutes=5),
                first_run_at_utc=first_run,
                payload={"symbols": ["EURUSD", "XAUUSD"]},
            )
        )
        assert scheduler.run_due(now_utc=first_run - timedelta(seconds=1)) == ()

        first = scheduler.run_due(now_utc=first_run + timedelta(minutes=12))
        repeated = scheduler.run_due(now_utc=first_run + timedelta(minutes=13))
        assert len(first) == len(repeated) == 1
        assert first[0].id == repeated[0].id
        assert first[0].available_at_utc == first_run + timedelta(minutes=10)
        assert first[0].payload == {"symbols": ["EURUSD", "XAUUSD"]}

        next_slot = scheduler.run_due(now_utc=first_run + timedelta(minutes=15))
        assert len(next_slot) == 1
        assert next_slot[0].id != first[0].id
        session.commit()

        rows = list(session.scalars(select(DurableJob).order_by(DurableJob.id)))
        assert len(rows) == 2
        assert all(row.status == "queued" for row in rows)


def test_scheduler_rejects_duplicate_schedule_ids_and_invalid_time() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        scheduler = InProcessScheduler(DurableJobRepository(session))
        schedule = IntervalSchedule(
            schedule_id="heartbeat",
            job_type="health.check",
            interval=timedelta(seconds=30),
            first_run_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
        )
        scheduler.register_interval(schedule)
        with pytest.raises(ValueError, match="already registered"):
            scheduler.register_interval(schedule)
        with pytest.raises(ValueError, match="UTC-aware"):
            scheduler.run_due(now_utc=datetime(2026, 1, 1))
        with pytest.raises(ValueError, match="positive"):
            IntervalSchedule(
                schedule_id="invalid",
                job_type="health.check",
                interval=timedelta(0),
                first_run_at_utc=datetime(2026, 1, 1, tzinfo=UTC),
            )
