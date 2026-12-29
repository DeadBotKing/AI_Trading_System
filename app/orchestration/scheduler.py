"""Small in-process interval scheduler backed by the durable PostgreSQL queue.

The scheduler only materializes due work; workers execute jobs separately.
Schedule definitions are registered by the application at startup. Missed
intervals are coalesced to the latest due slot so downtime cannot create an
unbounded catch-up burst. Deterministic slot keys make repeated ticks and
process restarts idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.data.models import DurableJob
from app.data.repositories import DurableJobRepository


def _utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
        raise ValueError(f"{field_name} must be UTC-aware")
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class IntervalSchedule:
    schedule_id: str
    job_type: str
    interval: timedelta
    first_run_at_utc: datetime
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.schedule_id.strip() or len(self.schedule_id.strip()) > 80:
            raise ValueError("schedule_id must contain 1..80 non-whitespace characters")
        if not self.job_type.strip() or len(self.job_type.strip()) > 96:
            raise ValueError("job_type must contain 1..96 non-whitespace characters")
        if self.interval.total_seconds() <= 0:
            raise ValueError("interval must be positive")
        if not isinstance(self.payload, dict):
            raise ValueError("payload must be a JSON object")
        _utc(self.first_run_at_utc, "first_run_at_utc")


class InProcessScheduler:
    """Turn due interval slots into durable, idempotent queue rows."""

    def __init__(self, jobs: DurableJobRepository) -> None:
        self._jobs = jobs
        self._schedules: dict[str, IntervalSchedule] = {}

    def register_interval(self, schedule: IntervalSchedule) -> None:
        schedule_id = schedule.schedule_id.strip()
        if schedule_id in self._schedules:
            raise ValueError(f"schedule_id is already registered: {schedule_id}")
        self._schedules[schedule_id] = schedule

    def run_due(self, *, now_utc: datetime | None = None) -> tuple[DurableJob, ...]:
        now = _utc(now_utc or datetime.now(UTC), "now_utc")
        due_jobs: list[DurableJob] = []
        for schedule_id in sorted(self._schedules):
            schedule = self._schedules[schedule_id]
            first_run = _utc(schedule.first_run_at_utc, "first_run_at_utc")
            if now < first_run:
                continue
            elapsed_seconds = (now - first_run).total_seconds()
            slot = int(elapsed_seconds // schedule.interval.total_seconds())
            scheduled_at = first_run + schedule.interval * slot
            slot_key = scheduled_at.strftime("%Y%m%dT%H%M%S.%fZ")
            due_jobs.append(
                self._jobs.enqueue(
                    job_type=schedule.job_type,
                    idempotency_key=f"schedule:{schedule_id}:{slot_key}",
                    payload=dict(schedule.payload),
                    available_at_utc=scheduled_at,
                )
            )
        return tuple(due_jobs)
