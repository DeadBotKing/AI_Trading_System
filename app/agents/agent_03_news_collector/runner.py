"""Fault-isolated batch runner for configured Agent 3 feeds."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.rss import NewsSourceConfig
from app.agents.agent_03_news_collector.service import NewsIngestionReport, collect_feed


@dataclass(frozen=True, slots=True)
class NewsSourceFailure:
    source_key: str
    error_type: str
    message: str


@dataclass(frozen=True, slots=True)
class NewsCollectionBatchReport:
    attempted: int
    succeeded: int
    failed: int
    reports: tuple[NewsIngestionReport, ...]
    errors: tuple[NewsSourceFailure, ...]


class NewsCollectorRunner:
    """Collect enabled feeds independently; the caller owns the outer transaction."""

    def __init__(self, session: Session, registry: NewsSourceRegistry) -> None:
        self._session = session
        self._registry = registry

    def collect_all(
        self,
        *,
        ingested_at_utc: datetime | None = None,
        timeout_seconds: float = 15.0,
        max_bytes: int = 2_000_000,
        fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
    ) -> NewsCollectionBatchReport:
        reports: list[NewsIngestionReport] = []
        errors: list[NewsSourceFailure] = []
        sources: tuple[NewsSourceConfig, ...] = self._registry.enabled_sources
        for source in sources:
            try:
                with self._session.begin_nested():
                    report = collect_feed(
                        self._session,
                        source,
                        ingested_at_utc=ingested_at_utc,
                        timeout_seconds=timeout_seconds,
                        max_bytes=max_bytes,
                        fetcher=fetcher,
                    )
                reports.append(report)
            except (ValueError, OSError, TimeoutError) as exc:
                errors.append(
                    NewsSourceFailure(
                        source_key=source.source_key,
                        error_type=type(exc).__name__,
                        message=str(exc)[:500],
                    )
                )
        return NewsCollectionBatchReport(
            attempted=len(sources),
            succeeded=len(reports),
            failed=len(errors),
            reports=tuple(reports),
            errors=tuple(errors),
        )
