"""Narrow repositories for ingestion and durable jobs."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models import DurableJob, MarketRecord, NewsArticleRevision


class DuplicateRecord(ValueError):
    """An immutable record key/revision already exists."""


class MarketRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def append_revision(self, record: MarketRecord) -> MarketRecord:
        try:
            with self._session.begin_nested():
                self._session.add(record)
                self._session.flush()
        except IntegrityError as exc:
            raise DuplicateRecord("market record revision already exists") from exc
        return record


class NewsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def append_revision(self, article: NewsArticleRevision) -> NewsArticleRevision:
        try:
            with self._session.begin_nested():
                self._session.add(article)
                self._session.flush()
        except IntegrityError as exc:
            raise DuplicateRecord("news article revision already exists") from exc
        return article


class DurableJobRepository:
    """PostgreSQL queue with idempotent enqueue and SKIP LOCKED worker claims."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(
        self,
        *,
        job_type: str,
        idempotency_key: str,
        payload: dict[str, Any],
        available_at_utc: datetime | None = None,
    ) -> DurableJob:
        existing = self._session.scalar(
            select(DurableJob).where(DurableJob.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing
        row = DurableJob(
            job_type=job_type,
            idempotency_key=idempotency_key,
            status="queued",
            available_at_utc=available_at_utc or datetime.now(UTC),
            attempts=0,
            payload=payload,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            raise DuplicateRecord("job idempotency key already exists; reload and retry") from exc
        return row

    def claim(self, *, lease: timedelta = timedelta(minutes=2)) -> DurableJob | None:
        now = datetime.now(UTC)
        stmt = (
            select(DurableJob)
            .where(
                DurableJob.available_at_utc <= now,
                or_(
                    DurableJob.status == "queued",
                    (DurableJob.status == "running") & (DurableJob.locked_until_utc < now),
                ),
            )
            .order_by(DurableJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        row = self._session.scalar(stmt)
        if row is None:
            return None
        row.status = "running"
        row.locked_until_utc = now + lease
        row.attempts += 1
        self._session.flush()
        return row

    def complete(self, job_id: int) -> None:
        row = self._session.get(DurableJob, job_id)
        if row is None or row.status != "running":
            raise ValueError("only a claimed running job can be completed")
        row.status = "complete"
        row.locked_until_utc = None
        self._session.flush()

    def retry(self, job_id: int, *, available_at_utc: datetime) -> None:
        row = self._session.get(DurableJob, job_id)
        if row is None or row.status != "running":
            raise ValueError("only a claimed running job can be retried")
        row.status = "queued"
        row.available_at_utc = available_at_utc
        row.locked_until_utc = None
        self._session.flush()
