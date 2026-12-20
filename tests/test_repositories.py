"""Repository, queue and unit-of-work transaction tests."""
from typing import Any

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.data.models import Base, DurableJob
from app.data.repositories import DurableJobRepository
from app.data.unit_of_work import SqlAlchemyUnitOfWork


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
