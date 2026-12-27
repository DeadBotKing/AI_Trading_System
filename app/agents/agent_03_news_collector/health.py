"""Read-only health projection over durable Agent 3 feed lifecycle events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.models import AuditEvent


@dataclass(frozen=True, slots=True)
class NewsSourceHealth:
    source_key: str
    status: str
    last_attempted_at_utc: datetime | None
    last_success_at_utc: datetime | None
    consecutive_failures: int
    last_error_type: str | None


def load_news_source_health(
    session: Session,
    *,
    limit: int = 5_000,
) -> tuple[NewsSourceHealth, ...]:
    """Project latest source status from append-only audit history."""
    if not 1 <= limit <= 100_000:
        raise ValueError("limit must be between 1 and 100000")
    events = session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.event_type.in_(
                (
                    "news.feed.started",
                    "news.feed.staged",
                    "news.feed.failed",
                    "news.feed.committed",
                    "news.feed.rolled_back",
                )
            )
        )
        .order_by(AuditEvent.occurred_at_utc.desc(), AuditEvent.id.desc())
        .limit(limit)
    ).all()
    grouped: dict[str, list[AuditEvent]] = {}
    for row in events:
        source_key = row.payload.get("source_key")
        if isinstance(source_key, str) and source_key:
            grouped.setdefault(source_key, []).append(row)

    status_by_event = {
        "news.feed.started": "in_progress",
        "news.feed.staged": "in_progress",
        "news.feed.failed": "degraded",
        "news.feed.committed": "healthy",
        "news.feed.rolled_back": "rolled_back",
    }
    health: list[NewsSourceHealth] = []
    for source_key, rows in grouped.items():
        latest = rows[0]
        last_attempt = next(
            (row.occurred_at_utc for row in rows if row.event_type == "news.feed.started"),
            None,
        )
        last_success = next(
            (
                row.occurred_at_utc
                for row in rows
                if row.event_type == "news.feed.committed"
            ),
            None,
        )
        last_error = next(
            (
                str(row.payload.get("error_type"))
                for row in rows
                if row.event_type == "news.feed.failed"
                and row.payload.get("error_type") is not None
            ),
            None,
        )
        consecutive_failures = 0
        for row in rows:
            if row.event_type == "news.feed.committed":
                break
            if row.event_type == "news.feed.failed":
                consecutive_failures += 1
        health.append(
            NewsSourceHealth(
                source_key=source_key,
                status=status_by_event.get(latest.event_type, "unknown"),
                last_attempted_at_utc=last_attempt,
                last_success_at_utc=last_success,
                consecutive_failures=consecutive_failures,
                last_error_type=last_error,
            )
        )
    return tuple(sorted(health, key=lambda item: item.source_key))
