"""Agent 1 orchestration over the existing read-only MT5 adapter."""

from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import (
    HistoryIngestionReport,
    fetch_available_history,
    persist_history_batch,
)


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
            raise RuntimeError(
                "MarketDataCollector requires a session with no active transaction"
            )

        fetched = []
        for symbol in symbols:
            for timeframe in timeframes:
                metadata, batch = fetch_available_history(
                    self._client,
                    symbol,
                    timeframe,
                    max_bars=max_bars,
                )
                fetched.append((symbol, timeframe, metadata, batch))

        reports: list[HistoryIngestionReport] = []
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
        return tuple(reports)
