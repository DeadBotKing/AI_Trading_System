"""Fault-isolated batch runner with bounded retries for configured Agent 3 feeds."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.rss import (
    CollectedNewsArticle,
    NewsFeedError,
    NewsSourceConfig,
    parse_feed,
)
from app.agents.agent_03_news_collector.service import (
    NewsIngestionReport,
    TransientNewsFeedError,
    fetch_feed_payload,
    persist_articles,
)


def _safe_failure_message(error: Exception) -> str:
    if isinstance(error, TransientNewsFeedError):
        return "temporary feed transport failure"
    if isinstance(error, NewsFeedError):
        return "feed payload validation failed"
    if isinstance(error, ValueError):
        return "feed configuration or fetcher validation failed"
    return "unexpected feed collection failure"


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
        self._last_request_by_host: dict[str, float] = {}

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
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> NewsCollectionBatchReport:
        """Fetch and validate each feed before opening its persistence savepoint.

        Only transport failures explicitly classified as transient are retried.
        Expected source/format errors are isolated to that source. Database and
        programming errors are deliberately allowed to propagate to the caller.
        Network waits never hold a database transaction or savepoint open.
        """
        if not 0 <= retry_attempts <= 5:
            raise ValueError("retry_attempts must be between 0 and 5")
        if not 0 <= retry_backoff_seconds <= 30:
            raise ValueError("retry_backoff_seconds must be between 0 and 30")

        if self._session.in_transaction():
            raise RuntimeError("NewsCollectorRunner requires a session with no active transaction")

        reports: list[NewsIngestionReport] = []
        errors: list[NewsSourceFailure] = []
        pending_articles: list[tuple[NewsSourceConfig, tuple[CollectedNewsArticle, ...]]] = []
        sources: tuple[NewsSourceConfig, ...] = self._registry.enabled_sources
        for source in sources:
            payload: bytes | None = None
            for attempt in range(retry_attempts + 1):
                self._wait_for_host_interval(source, sleep_fn, monotonic_fn)
                try:
                    payload = fetch_feed_payload(
                        source,
                        timeout_seconds=timeout_seconds,
                        max_bytes=max_bytes,
                        fetcher=fetcher,
                    )
                    break
                except TransientNewsFeedError as exc:
                    if attempt < retry_attempts:
                        backoff = retry_backoff_seconds * (2**attempt)
                        delay = max(backoff, exc.retry_after_seconds or 0.0)
                        sleep_fn(min(delay, 60.0))
                        continue
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=_safe_failure_message(exc),
                        )
                    )
                except (ValueError, OSError, TimeoutError) as exc:
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=_safe_failure_message(exc),
                        )
                    )
                    break

            if payload is None:
                continue

            try:
                articles = parse_feed(
                    source,
                    payload,
                    ingested_at_utc=ingested_at_utc,
                    max_payload_bytes=max_bytes,
                )
            except NewsFeedError as exc:
                errors.append(
                    NewsSourceFailure(
                        source_key=source.source_key,
                        error_type=type(exc).__name__,
                        message=_safe_failure_message(exc),
                    )
                )
                continue

            pending_articles.append((source, articles))

        # Complete every network request and parse operation before the first
        # database write. This keeps later feeds outside the caller-owned DB
        # transaction as well as outside individual savepoints.
        for source, articles in pending_articles:
            # Do not catch persistence exceptions here. A failed DB transaction
            # must fail the batch, not be misreported as an unavailable feed.
            with self._session.begin_nested():
                report = persist_articles(self._session, source, articles)
            reports.append(report)

        return NewsCollectionBatchReport(
            attempted=len(sources),
            succeeded=len(reports),
            failed=len(errors),
            reports=tuple(reports),
            errors=tuple(errors),
        )

    def _wait_for_host_interval(
        self,
        source: NewsSourceConfig,
        sleep_fn: Callable[[float], None],
        monotonic_fn: Callable[[], float],
    ) -> None:
        interval = source.min_interval_seconds
        host = urlsplit(source.feed_url).hostname
        if interval <= 0 or host is None:
            return
        host_key = host.lower().rstrip(".")
        now = monotonic_fn()
        previous = self._last_request_by_host.get(host_key)
        if previous is not None:
            delay = interval - (now - previous)
            if delay > 0:
                sleep_fn(delay)
        self._last_request_by_host[host_key] = monotonic_fn()
