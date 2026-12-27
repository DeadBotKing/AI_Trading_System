"""Fault-isolated batch runner with bounded retries and durable Agent 3 audit."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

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
from app.data.models import AuditEvent

logger = logging.getLogger(__name__)

_AUDIT_ACTOR = "agent_03_news_collector"
_AUDIT_PENDING_KEY = "agent_03_news_audit_pending_outcomes"
_AUDIT_LISTENER_KEY = "agent_03_news_audit_listener_attached"


def _append_audit_event(
    factory: Callable[[], Session],
    *,
    event_type: str,
    run_id: str,
    payload: dict[str, object],
) -> None:
    """Commit one lifecycle event in a session independent of article persistence."""
    audit_session: Session | None = None
    try:
        audit_session = factory()
        audit_session.add(
            AuditEvent(
                actor=_AUDIT_ACTOR,
                event_type=event_type,
                correlation_id=run_id,
                occurred_at_utc=datetime.now(UTC),
                payload=payload,
            )
        )
        audit_session.commit()
    except Exception:
        if audit_session is not None:
            audit_session.rollback()
        raise
    finally:
        if audit_session is not None:
            audit_session.close()


def _try_append_audit_event(
    factory: Callable[[], Session] | None,
    *,
    event_type: str,
    run_id: str,
    payload: dict[str, object],
) -> None:
    if factory is None:
        return
    try:
        _append_audit_event(factory, event_type=event_type, run_id=run_id, payload=payload)
    except Exception as exc:
        logger.warning(
            "News-feed audit event could not be persisted",
            extra={
                "event": "news_feed_audit_write_failed",
                "collection_run_id": run_id,
                "audit_event_type": event_type,
                "error_type": type(exc).__name__,
            },
        )


def _watch_caller_transaction(
    session: Session,
    factory: Callable[[], Session],
    *,
    run_id: str,
    payload: dict[str, object],
) -> None:
    """Record commit/rollback after the caller-owned article transaction ends."""
    pending = session.info.setdefault(_AUDIT_PENDING_KEY, [])
    pending.append((factory, run_id, payload))
    if session.info.get(_AUDIT_LISTENER_KEY):
        return

    def finalize(event_type: str) -> None:
        # A savepoint is not the transaction boundary for staged article rows.
        if session.in_nested_transaction():
            return
        queued = session.info.get(_AUDIT_PENDING_KEY, [])
        if not queued:
            return
        # Drain before writing so a later transaction on this same Session can
        # reuse the one pair of listeners without replaying prior outcomes.
        session.info[_AUDIT_PENDING_KEY] = []
        for pending_factory, pending_run_id, pending_payload in queued:
            _try_append_audit_event(
                pending_factory,
                event_type=event_type,
                run_id=pending_run_id,
                payload=pending_payload,
            )

    def on_commit(target: Session) -> None:
        finalize("news.feed.committed")

    def on_rollback(target: Session) -> None:
        finalize("news.feed.rolled_back")

    def on_transaction_end(target: Session, transaction: SessionTransaction) -> None:
        # Session.close() rolls back an open outer transaction without emitting
        # after_rollback. An outer transaction ending with pending audit rows
        # therefore represents an implicit rollback.
        if transaction.parent is None:
            finalize("news.feed.rolled_back")

    event.listen(session, "after_commit", on_commit)
    event.listen(session, "after_rollback", on_rollback)
    event.listen(session, "after_transaction_end", on_transaction_end)
    # Keep one listener set for the Session lifetime. Removing listeners from
    # inside their own SQLAlchemy dispatch mutates the dispatch collection;
    # accumulating listeners per collection run would leak callbacks instead.
    session.info[_AUDIT_LISTENER_KEY] = True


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
    run_id: str


@dataclass(frozen=True, slots=True)
class _PendingFeed:
    source: NewsSourceConfig
    articles: tuple[CollectedNewsArticle, ...]
    audit_payload: dict[str, object]
    attempt_count: int
    started_monotonic: float


class NewsCollectorRunner:
    """Collect enabled feeds independently; the caller owns the outer transaction.

    If an audit session factory is supplied, feed lifecycle events are committed
    independently. Start-audit failure is fail-closed before network I/O; final
    commit/rollback events are appended only after the caller transaction ends.
    """

    def __init__(
        self,
        session: Session,
        registry: NewsSourceRegistry,
        *,
        audit_session_factory: Callable[[], Session] | None = None,
    ) -> None:
        self._session = session
        self._registry = registry
        self._audit_session_factory = audit_session_factory
        self._last_request_by_host: dict[str, float] = {}
        self._min_interval_by_host: dict[str, float] = {}
        for source in registry.enabled_sources:
            host = urlsplit(source.feed_url).hostname
            if host is None:
                continue
            host_key = host.encode("idna").decode("ascii").lower().rstrip(".")
            self._min_interval_by_host[host_key] = max(
                self._min_interval_by_host.get(host_key, 0.0),
                source.min_interval_seconds,
            )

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
        """Fetch/parse all feeds before persistence; retries are transport-only."""
        if not 0 <= retry_attempts <= 5:
            raise ValueError("retry_attempts must be between 0 and 5")
        if not 0 <= retry_backoff_seconds <= 30:
            raise ValueError("retry_backoff_seconds must be between 0 and 30")
        if self._session.in_transaction():
            raise RuntimeError("NewsCollectorRunner requires a session with no active transaction")

        run_id = uuid4().hex
        reports: list[NewsIngestionReport] = []
        errors: list[NewsSourceFailure] = []
        pending_feeds: list[_PendingFeed] = []
        sources = self._registry.enabled_sources

        for source in sources:
            source_run_id = uuid4().hex
            started_at_utc = datetime.now(UTC)
            started_monotonic = monotonic_fn()
            feed_host = urlsplit(source.feed_url).hostname
            audit_payload: dict[str, object] = {
                "run_id": run_id,
                "source_run_id": source_run_id,
                "source_key": source.source_key,
                "provider": source.provider,
                "feed_host": feed_host or "",
                "started_at_utc": started_at_utc.isoformat(),
            }
            # This independent commit must succeed before the first request.
            if self._audit_session_factory is not None:
                _append_audit_event(
                    self._audit_session_factory,
                    event_type="news.feed.started",
                    run_id=run_id,
                    payload=audit_payload,
                )

            payload: bytes | None = None
            attempt_count = 0
            for attempt in range(retry_attempts + 1):
                self._wait_for_host_interval(source, sleep_fn, monotonic_fn)
                attempt_count = attempt + 1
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
                        if delay <= 60.0:
                            sleep_fn(delay)
                            continue
                        # Do not shorten a provider's Retry-After value. Defer
                        # long waits to the next scheduled collector invocation.
                        failure_phase = "retry_deferred"
                    else:
                        failure_phase = "fetch"
                    self._record_failure(
                        run_id,
                        audit_payload,
                        phase=failure_phase,
                        attempt_count=attempt_count,
                        started_monotonic=started_monotonic,
                        monotonic_fn=monotonic_fn,
                        error=exc,
                    )
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=_safe_failure_message(exc),
                        )
                    )
                    if failure_phase == "retry_deferred":
                        break
                except (ValueError, OSError, TimeoutError) as exc:
                    self._record_failure(
                        run_id,
                        audit_payload,
                        phase="fetch",
                        attempt_count=attempt_count,
                        started_monotonic=started_monotonic,
                        monotonic_fn=monotonic_fn,
                        error=exc,
                    )
                    errors.append(
                        NewsSourceFailure(
                            source_key=source.source_key,
                            error_type=type(exc).__name__,
                            message=_safe_failure_message(exc),
                        )
                    )
                    break
                except Exception as exc:
                    self._record_failure(
                        run_id,
                        audit_payload,
                        phase="fetch",
                        attempt_count=attempt_count,
                        started_monotonic=started_monotonic,
                        monotonic_fn=monotonic_fn,
                        error=exc,
                    )
                    raise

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
                self._record_failure(
                    run_id,
                    audit_payload,
                    phase="parse",
                    attempt_count=attempt_count,
                    started_monotonic=started_monotonic,
                    monotonic_fn=monotonic_fn,
                    error=exc,
                )
                errors.append(
                    NewsSourceFailure(
                        source_key=source.source_key,
                        error_type=type(exc).__name__,
                        message=_safe_failure_message(exc),
                    )
                )
                continue
            except Exception as exc:
                self._record_failure(
                    run_id,
                    audit_payload,
                    phase="parse",
                    attempt_count=attempt_count,
                    started_monotonic=started_monotonic,
                    monotonic_fn=monotonic_fn,
                    error=exc,
                )
                raise

            pending_feeds.append(
                _PendingFeed(
                    source=source,
                    articles=articles,
                    audit_payload=audit_payload,
                    attempt_count=attempt_count,
                    started_monotonic=started_monotonic,
                )
            )

        # Every network operation and parse has completed before the first write.
        for pending in pending_feeds:
            try:
                with self._session.begin_nested():
                    report = persist_articles(
                        self._session,
                        pending.source,
                        pending.articles,
                    )
            except Exception as exc:
                self._record_failure(
                    run_id,
                    pending.audit_payload,
                    phase="persistence",
                    attempt_count=pending.attempt_count,
                    started_monotonic=pending.started_monotonic,
                    monotonic_fn=monotonic_fn,
                    error=exc,
                )
                raise

            reports.append(report)
            outcome_payload = {
                **pending.audit_payload,
                "attempt_count": pending.attempt_count,
                "parsed": report.parsed,
                "inserted": report.inserted,
                "unchanged": report.unchanged,
                "revisions": report.revisions,
                "duration_ms": max(
                    0,
                    int((monotonic_fn() - pending.started_monotonic) * 1000),
                ),
            }
            if self._audit_session_factory is not None:
                _watch_caller_transaction(
                    self._session,
                    self._audit_session_factory,
                    run_id=run_id,
                    payload=outcome_payload,
                )
                try:
                    _append_audit_event(
                        self._audit_session_factory,
                        event_type="news.feed.staged",
                        run_id=run_id,
                        payload=outcome_payload,
                    )
                except Exception as exc:
                    _try_append_audit_event(
                        self._audit_session_factory,
                        event_type="news.feed.failed",
                        run_id=run_id,
                        payload={
                            **pending.audit_payload,
                            "phase": "audit_staged",
                            "attempt_count": pending.attempt_count,
                            "error_type": type(exc).__name__,
                        },
                    )
                    raise

        return NewsCollectionBatchReport(
            attempted=len(sources),
            succeeded=len(reports),
            failed=len(errors),
            reports=tuple(reports),
            errors=tuple(errors),
            run_id=run_id,
        )

    def _record_failure(
        self,
        run_id: str,
        audit_payload: dict[str, object],
        *,
        phase: str,
        attempt_count: int,
        started_monotonic: float,
        monotonic_fn: Callable[[], float],
        error: Exception,
    ) -> None:
        _try_append_audit_event(
            self._audit_session_factory,
            event_type="news.feed.failed",
            run_id=run_id,
            payload={
                **audit_payload,
                "phase": phase,
                "attempt_count": attempt_count,
                "duration_ms": max(
                    0,
                    int((monotonic_fn() - started_monotonic) * 1000),
                ),
                "error_type": type(error).__name__,
            },
        )

    def _wait_for_host_interval(
        self,
        source: NewsSourceConfig,
        sleep_fn: Callable[[float], None],
        monotonic_fn: Callable[[], float],
    ) -> None:
        host = urlsplit(source.feed_url).hostname
        if host is None:
            return
        host_key = host.encode("idna").decode("ascii").lower().rstrip(".")
        interval = self._min_interval_by_host.get(host_key, source.min_interval_seconds)
        if interval <= 0:
            return
        now = monotonic_fn()
        previous = self._last_request_by_host.get(host_key)
        if previous is not None:
            delay = interval - (now - previous)
            if delay > 0:
                sleep_fn(delay)
        self._last_request_by_host[host_key] = monotonic_fn()
