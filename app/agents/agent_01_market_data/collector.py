"""Agent 1 orchestration over the existing read-only MT5 adapter."""

from collections.abc import Sequence
import logging
from dataclasses import replace
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from sqlalchemy.orm import Session

from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import (
    HistoryIngestionReport,
    fetch_available_history,
    persist_history_batch,
)


logger = logging.getLogger(__name__)


class MarketDataCollector:
    """Collect maximum available broker history without exposing execution methods.

    Every MT5 request is completed before the first database write. This keeps
    broker/network latency outside the SQLAlchemy transaction while preserving
    one caller-owned transaction for the resulting batch of persisted records.
    The agent never commits or changes broker/account configuration.
    """

    def __init__(self, client: Mt5ReadOnlyClient) -> None:
        self._client = client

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
        except Exception:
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
        except Exception:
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
        logger.info(
            "Market-data collection staged in caller transaction",
            extra={
                "event": "market_data_collection_staged",
                "completed_at_utc": finished_at_utc.isoformat(),
                "persistence_status": "staged_in_caller_transaction",
                "duration_ms": duration_ms,
                "inserted_bars": sum(report.inserted_bars for report in reports),
                "revised_bars": sum(report.revised_bars for report in reports),
                "duplicate_bars": sum(report.duplicate_bars for report in reports),
                "rejected_bars": sum(report.rejected_bars for report in reports),
                "quality_flagged_bars": sum(
                    report.quality_flagged_bars for report in reports
                ),
                "gap_candidate_count": sum(
                    len(report.gap_candidates) for report in reports
                ),
                "limit_reached_pairs": sum(report.limit_reached for report in reports),
                **common_log_fields,
            },
        )
        return audited_reports
