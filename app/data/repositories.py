"""Narrow repositories for ingestion and durable jobs."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models import DurableJob, MarketRecord, NewsArticleRevision


class DuplicateRecord(ValueError):
    """An immutable record key/revision already exists."""


def _require_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
        raise ValueError(f"{field_name} must be UTC-aware")
    return value.astimezone(UTC)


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
    """PostgreSQL queue with idempotent enqueue and SKIP LOCKED worker claims.

    A worker owns a claim until completion/retry or lease expiry. Expired and
    orphaned running rows are reclaimable; an enqueue race resolves to the
    already-persisted row rather than turning a duplicate request into failure.
    """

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
        normalized_type = job_type.strip()
        normalized_key = idempotency_key.strip()
        if not normalized_type or len(normalized_type) > 96:
            raise ValueError("job_type must contain 1..96 non-whitespace characters")
        if not normalized_key or len(normalized_key) > 160:
            raise ValueError("idempotency_key must contain 1..160 non-whitespace characters")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        available_at = _require_utc(
            available_at_utc or datetime.now(UTC), "available_at_utc"
        )

        existing = self._session.scalar(
            select(DurableJob).where(DurableJob.idempotency_key == normalized_key)
        )
        if existing is not None:
            return existing

        row = DurableJob(
            job_type=normalized_type,
            idempotency_key=normalized_key,
            status="queued",
            available_at_utc=available_at,
            attempts=0,
            payload=dict(payload),
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            # Another transaction may have won the unique-key race. The
            # savepoint keeps the caller's outer transaction usable.
            existing = self._session.scalar(
                select(DurableJob).where(DurableJob.idempotency_key == normalized_key)
            )
            if existing is not None:
                return existing
            raise DuplicateRecord("job idempotency key already exists") from exc
        return row

    def claim(
        self,
        *,
        lease: timedelta = timedelta(minutes=2),
        now_utc: datetime | None = None,
    ) -> DurableJob | None:
        if not isinstance(lease, timedelta) or lease.total_seconds() <= 0:
            raise ValueError("lease must be a positive timedelta")
        now = _require_utc(now_utc or datetime.now(UTC), "now_utc")
        reclaimable = or_(
            DurableJob.status == "queued",
            (
                (DurableJob.status == "running")
                & or_(
                    DurableJob.locked_until_utc.is_(None),
                    DurableJob.locked_until_utc <= now,
                )
            ),
        )
        stmt = (
            select(DurableJob)
            .where(DurableJob.available_at_utc <= now, reclaimable)
            .order_by(DurableJob.available_at_utc, DurableJob.id)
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
        available_at = _require_utc(available_at_utc, "available_at_utc")
        row = self._session.get(DurableJob, job_id)
        if row is None or row.status != "running":
            raise ValueError("only a claimed running job can be retried")
        row.status = "queued"
        row.available_at_utc = available_at
        row.locked_until_utc = None
        self._session.flush()
