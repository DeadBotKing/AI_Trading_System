"""Repository, queue and unit-of-work transaction tests."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.data.models import Base, DurableJob
from app.data.repositories import DurableJobRepository
from app.data.unit_of_work import SqlAlchemyUnitOfWork
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker


def factory() -> sessionmaker[Session]:
    engine = create_engine("sqlite://")

    # SQLite's legacy transaction mode does not BEGIN before SAVEPOINT.
    # A released savepoint can therefore survive Session.rollback(). Make
    # transaction boundaries explicit so nested repository savepoints behave
    # like the PostgreSQL transaction semantics exercised in production.
    @event.listens_for(engine, "connect")
    def _disable_driver_transaction_control(
        dbapi_connection: Any, _connection_record: Any
    ) -> None:
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin_transaction(connection: Connection) -> None:
        connection.exec_driver_sql("BEGIN")

    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_queue_enqueue_is_idempotent_and_claimable() -> None:
    sessions = factory()
    with sessions() as session:
        repo = DurableJobRepository(session)
        first = repo.enqueue(job_type="test", idempotency_key="job-1", payload={"x": 1})
        session.commit()
        second = repo.enqueue(job_type="test", idempotency_key="job-1", payload={"x": 2})
        assert first.id == second.id
        claimed = repo.claim()
        assert claimed is not None
        assert claimed.status == "running"
        assert claimed.attempts == 1
        repo.complete(claimed.id)
        session.commit()
        completed = session.scalar(select(DurableJob).where(DurableJob.id == first.id))
        assert completed is not None
        assert completed.status == "complete"
        assert completed.locked_until_utc is None


def test_queue_retry_requeues_and_increments_attempts_on_reclaim() -> None:
    sessions = factory()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with sessions() as session:
        repo = DurableJobRepository(session)
        row = repo.enqueue(
            job_type="test",
            idempotency_key="retry-job",
            payload={},
            available_at_utc=now,
        )
        first = repo.claim(now_utc=now)
        assert first is not None and first.id == row.id
        repo.retry(first.id, available_at_utc=now + timedelta(minutes=1))
        assert repo.claim(now_utc=now + timedelta(seconds=30)) is None
        second = repo.claim(now_utc=now + timedelta(minutes=1))
        assert second is not None
        assert second.id == row.id
        assert second.attempts == 2


def test_expired_and_orphaned_job_leases_are_reclaimable() -> None:
    sessions = factory()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with sessions() as session:
        repo = DurableJobRepository(session)
        row = repo.enqueue(
            job_type="test",
            idempotency_key="lease-job",
            payload={},
            available_at_utc=now,
        )
        first = repo.claim(now_utc=now, lease=timedelta(seconds=10))
        assert first is not None and first.id == row.id
        assert repo.claim(now_utc=now + timedelta(seconds=9)) is None
        second = repo.claim(now_utc=now + timedelta(seconds=10))
        assert second is not None and second.id == row.id
        assert second.attempts == 2
        second.locked_until_utc = None
        session.flush()
        third = repo.claim(now_utc=now + timedelta(seconds=11))
        assert third is not None and third.id == row.id
        assert third.attempts == 3


@pytest.mark.parametrize("lease", [timedelta(0), timedelta(seconds=-1)])
def test_queue_rejects_non_positive_lease(lease: timedelta) -> None:
    with factory()() as session:
        with pytest.raises(ValueError, match="positive timedelta"):
            DurableJobRepository(session).claim(lease=lease)


@pytest.mark.parametrize(
    ("job_type", "key", "payload"),
    [
        (" ", "valid", {}),
        ("x" * 97, "valid", {}),
        ("valid", " ", {}),
        ("valid", "x" * 161, {}),
        ("valid", "valid", []),
    ],
)
def test_queue_rejects_invalid_job_envelopes(
    job_type: str, key: str, payload: object
) -> None:
    with factory()() as session:
        with pytest.raises(ValueError):
            DurableJobRepository(session).enqueue(
                job_type=job_type,
                idempotency_key=key,
                payload=payload,  # type: ignore[arg-type]
            )


def test_queue_rejects_naive_schedule_and_retry_timestamps() -> None:
    sessions = factory()
    with sessions() as session:
        repo = DurableJobRepository(session)
        with pytest.raises(ValueError, match="UTC-aware"):
            repo.enqueue(
                job_type="test",
                idempotency_key="naive-enqueue",
                payload={},
                available_at_utc=datetime(2026, 1, 1),
            )
        row = repo.enqueue(job_type="test", idempotency_key="naive-retry", payload={})
        claimed = repo.claim()
        assert claimed is not None and claimed.id == row.id
        with pytest.raises(ValueError, match="UTC-aware"):
            repo.retry(row.id, available_at_utc=datetime(2026, 1, 1))


def test_uow_commits_on_success_and_rolls_back_on_error() -> None:
    sessions = factory()
    with SqlAlchemyUnitOfWork(sessions) as uow:
        uow.jobs.enqueue(job_type="test", idempotency_key="committed", payload={})
    with pytest.raises(RuntimeError):
        with SqlAlchemyUnitOfWork(sessions) as uow:
            uow.jobs.enqueue(job_type="test", idempotency_key="rolled-back", payload={})
            raise RuntimeError("abort transaction")
    with sessions() as session:
        keys = set(session.scalars(select(DurableJob.idempotency_key)))
        assert "committed" in keys
        assert "rolled-back" not in keys
