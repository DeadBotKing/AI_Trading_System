"""Fault-isolated batch runner with bounded retries for configured Agent 3 feeds."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.rss import NewsSourceConfig, parse_feed
from app.agents.agent_03_news_collector.service import (
    NewsIngestionReport,
    TransientNewsFeedError,
    fetch_feed_payload,
    ingest_feed,
)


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
        retry_attempts: int = 2,
        retry_backoff_seconds: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> NewsCollectionBatchReport:
        """Fetch outside database transactions and persist each feed atomically.

        retry_attempts counts retries after the first request. Only failures
        explicitly classified as transient by the transport layer are retried.
        Network waits never hold a database transaction or savepoint open.
        """
        if not 0 <= retry_attempts <= 5:
            raise ValueError("retry_attempts must be between 0 and 5")
        if not 0 <= retry_backoff_seconds <= 30:
            raise ValueError("retry_backoff_seconds must be between 0 and 30")

        reports: list[NewsIngestionReport] = []
        errors: list[NewsSourceFailure] = []
        sources: tuple[NewsSourceConfig, ...] = self._registry.enabled_sources
        for source in sources:
            for attempt in range(retry_attempts + 1):
                try:
                    payload = fetch_feed_payload(
                        source,
                        timeout_seconds=timeout_seconds,
                        max_bytes=max_bytes,
                        fetcher=fetcher,
                    )
                    # Parsing and persistence are bounded by a per-source savepoint;
                    # a malformed feed cannot poison successful earlier/later feeds.
                    with self._session.begin_nested():
                        report = ingest_feed(
                            self._session,
                            source,
                            payload,
                            ingested_at_utc=ingested_at_utc,
                        )
                    reports.append(report)
                    break
                except TransientNewsFeedError as exc:
                    if attempt < retry_attempts:
                        sleep_fn(min(retry_backoff_seconds * (2**attempt), 60.0))
                        continue
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=str(exc)[:500],
                        )
                    )
                except (ValueError, OSError, TimeoutError) as exc:
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=str(exc)[:500],
                        )
                    )
                    break

        return NewsCollectionBatchReport(
            attempted=len(sources),
            succeeded=len(reports),
            failed=len(errors),
            reports=tuple(reports),
            errors=tuple(errors),
        )
