"""Agent 1 orchestration over the existing read-only MT5 adapter."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.data.models import AuditEvent
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import (
    HistoryIngestionReport,
    fetch_available_history,
    persist_history_batch,
)

logger = logging.getLogger(__name__)

_AUDIT_ACTOR = "agent_01_market_data"
_AUDIT_PENDING_KEY = "agent_01_market_data_audit_pending_outcomes"
_AUDIT_LISTENER_KEY = "agent_01_market_data_audit_listener_attached"


def _append_audit_event(
    factory: sessionmaker[Session],
    *,
    event_type: str,
    run_id: str,
    payload: dict[str, object],
) -> None:
    """Commit one audit row through a session independent of the caller transaction."""
    audit_session = factory()
    try:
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
        audit_session.rollback()
        raise
    finally:
        audit_session.close()


def _try_append_audit_event(
    factory: sessionmaker[Session] | None,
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
            "Market-data audit event could not be persisted",
            extra={
                "event": "market_data_collection_audit_write_failed",
                "collection_run_id": run_id,
                "audit_event_type": event_type,
                "error_type": type(exc).__name__,
            },
        )


def _watch_caller_transaction(
    session: Session,
    factory: sessionmaker[Session],
    *,
    run_id: str,
) -> None:
    """Append caller-owned transaction outcomes, including implicit close rollback."""
    pending = session.info.setdefault(_AUDIT_PENDING_KEY, [])
    pending.append((factory, run_id))
    if session.info.get(_AUDIT_LISTENER_KEY):
        return

    def finalize(event_type: str) -> None:
        # A savepoint is not the transaction boundary for staged market data.
        if session.in_nested_transaction():
            return
        queued = session.info.get(_AUDIT_PENDING_KEY, [])
        if not queued:
            return
        session.info[_AUDIT_PENDING_KEY] = []
        for pending_factory, pending_run_id in queued:
            try:
                _append_audit_event(
                    pending_factory,
                    event_type=event_type,
                    run_id=pending_run_id,
                    payload={"collection_run_id": pending_run_id},
                )
            except Exception as exc:
                # The caller's transaction outcome has already happened. An
                # audit outage must not reverse or misreport that outcome.
                logger.warning(
                    "Market-data transaction outcome audit could not be persisted",
                    extra={
                        "event": "market_data_collection_audit_outcome_failed",
                        "collection_run_id": pending_run_id,
                        "outcome_event_type": event_type,
                        "error_type": type(exc).__name__,
                    },
                )

    def on_commit(target: Session) -> None:
        finalize("market_data.collection.committed")

    def on_rollback(target: Session) -> None:
        finalize("market_data.collection.rolled_back")

    def on_transaction_end(target: Session, transaction: SessionTransaction) -> None:
        # Session.close() implicitly rolls back an open outer transaction but
        # does not emit after_rollback; an undrained outer end is a rollback.
        if transaction.parent is None:
            finalize("market_data.collection.rolled_back")

    event.listen(session, "after_commit", on_commit)
    event.listen(session, "after_rollback", on_rollback)
    event.listen(session, "after_transaction_end", on_transaction_end)
    session.info[_AUDIT_LISTENER_KEY] = True


class MarketDataCollector:
    """Collect maximum available broker history without exposing execution methods.

    Every MT5 request is completed before the first database write. This keeps
    broker/network latency outside the SQLAlchemy transaction while preserving
    one caller-owned transaction for the resulting batch of persisted records.
    The agent never commits or changes broker/account configuration.

    When an audit session factory is supplied, lifecycle events are committed
    independently so they survive a rollback of the caller-owned data transaction.
    """

    def __init__(
        self,
        client: Mt5ReadOnlyClient,
        *,
        audit_session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self._client = client
        self._audit_session_factory = audit_session_factory

    def collect(
        self,
        session: Session,
        *,
        symbols: Sequence[str],
        timeframes: Sequence[Timeframe],
        max_bars: int = 2_000_000,
    ) -> tuple[HistoryIngestionReport, ...]:
        if not symbols or not timeframes:
            raise ValueError("symbols and timeframes must not be empty")
        if len(set(symbols)) != len(symbols):
            raise ValueError("symbols must be unique")
        if len(set(timeframes)) != len(timeframes):
            raise ValueError("timeframes must be unique")
        if any(not symbol.strip() for symbol in symbols):
            raise ValueError("symbols must not contain empty values")
        if not 1 <= max_bars <= 2_000_000:
            raise ValueError("max_bars must be between 1 and 2000000")
        if session.in_transaction():
            raise RuntimeError("MarketDataCollector requires a session with no active transaction")

        run_id = uuid4().hex
        started_at_utc = datetime.now(UTC)
        started_monotonic = perf_counter()
        pair_count = len(symbols) * len(timeframes)
        common_log_fields = {
            "collection_run_id": run_id,
            "symbols": tuple(symbols),
            "timeframes": tuple(timeframe.value for timeframe in timeframes),
            "max_bars": max_bars,
            "pair_count": pair_count,
            "started_at_utc": started_at_utc.isoformat(),
        }
        started_payload: dict[str, object] = {
            "collection_run_id": run_id,
            "symbols": list(symbols),
            "timeframes": [timeframe.value for timeframe in timeframes],
            "max_bars": max_bars,
            "pair_count": pair_count,
            "started_at_utc": started_at_utc.isoformat(),
        }
        # This is deliberately before the first broker request. If the required
        # start audit cannot be committed, collection must not touch the broker.
        if self._audit_session_factory is not None:
            _append_audit_event(
                self._audit_session_factory,
                event_type="market_data.collection.started",
                run_id=run_id,
                payload=started_payload,
            )
        logger.info(
            "Market-data collection started",
            extra={"event": "market_data_collection_started", **common_log_fields},
        )

        fetched = []
        try:
            for symbol in symbols:
                for timeframe in timeframes:
                    metadata, batch = fetch_available_history(
                        self._client,
                        symbol,
                        timeframe,
                        max_bars=max_bars,
                    )
                    fetched.append((symbol, timeframe, metadata, batch))
        except Exception as exc:
            logger.exception(
                "Market-data collection failed during broker fetch",
                extra={
                    "event": "market_data_collection_failed",
                    "phase": "fetch",
                    "completed_fetch_pairs": len(fetched),
                    "duration_ms": int((perf_counter() - started_monotonic) * 1000),
                    **common_log_fields,
                },
            )
            _try_append_audit_event(
                self._audit_session_factory,
                event_type="market_data.collection.failed",
                run_id=run_id,
                payload={
                    "collection_run_id": run_id,
                    "phase": "fetch",
                    "error_type": type(exc).__name__,
                    "completed_fetch_pairs": len(fetched),
                },
            )
            raise

        reports: list[HistoryIngestionReport] = []
        try:
            # One savepoint makes the complete multi-pair persistence phase atomic.
            # The caller still owns the outer transaction and final commit/rollback.
            with session.begin_nested():
                for symbol, timeframe, metadata, batch in fetched:
                    reports.append(
                        persist_history_batch(
                            session,
                            symbol,
                            timeframe,
                            metadata,
                            batch,
                        )
                    )
        except Exception as exc:
            logger.exception(
                "Market-data collection failed during persistence",
                extra={
                    "event": "market_data_collection_failed",
                    "phase": "persist",
                    "fetched_pairs": len(fetched),
                    "persisted_pairs_before_failure": len(reports),
                    "duration_ms": int((perf_counter() - started_monotonic) * 1000),
                    **common_log_fields,
                },
            )
            _try_append_audit_event(
                self._audit_session_factory,
                event_type="market_data.collection.failed",
                run_id=run_id,
                payload={
                    "collection_run_id": run_id,
                    "phase": "persist",
                    "error_type": type(exc).__name__,
                    "fetched_pairs": len(fetched),
                    "persisted_pairs_before_failure": len(reports),
                },
            )
            raise

        finished_at_utc = datetime.now(UTC)
        duration_ms = int((perf_counter() - started_monotonic) * 1000)
        audited_reports = tuple(
            replace(
                report,
                collection_run_id=run_id,
                collection_started_at_utc=started_at_utc,
                collection_finished_at_utc=finished_at_utc,
                collection_duration_ms=duration_ms,
            )
            for report in reports
        )
        staged_payload: dict[str, object] = {
            "collection_run_id": run_id,
            "completed_at_utc": finished_at_utc.isoformat(),
            "persistence_status": "staged_in_caller_transaction",
            "duration_ms": duration_ms,
            "requested_pairs": pair_count,
            "fetched_pairs": len(fetched),
            "inserted_bars": sum(report.inserted_bars for report in reports),
            "revised_bars": sum(report.revised_bars for report in reports),
            "duplicate_bars": sum(report.duplicate_bars for report in reports),
            "rejected_bars": sum(report.rejected_bars for report in reports),
            "quality_flagged_bars": sum(report.quality_flagged_bars for report in reports),
            "gap_candidate_count": sum(len(report.gap_candidates) for report in reports),
            "limit_reached_pairs": sum(report.limit_reached for report in reports),
        }
        if self._audit_session_factory is not None:
            # Register the caller's final transaction outcome before writing the
            # staged event, so an audit-storage failure cannot leave the run
            # without a committed/rolled-back outcome if the caller decides to
            # continue with its transaction.
            _watch_caller_transaction(
                session,
                self._audit_session_factory,
                run_id=run_id,
            )
            try:
                _append_audit_event(
                    self._audit_session_factory,
                    event_type="market_data.collection.staged",
                    run_id=run_id,
                    payload=staged_payload,
                )
            except Exception as exc:
                _try_append_audit_event(
                    self._audit_session_factory,
                    event_type="market_data.collection.failed",
                    run_id=run_id,
                    payload={
                        "collection_run_id": run_id,
                        "phase": "audit_staged",
                        "error_type": type(exc).__name__,
                    },
                )
                raise
        logger.info(
            "Market-data collection staged in caller transaction",
            extra={
                "event": "market_data_collection_staged",
                **staged_payload,
                **common_log_fields,
            },
        )
        return audited_reports
