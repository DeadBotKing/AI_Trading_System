"""Persistence and quality helpers for the read-only MT5 data bridge."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mt5.client import (
    BrokerSymbolMetadata,
    HistoryBatch,
    Mt5Bar,
    Mt5ReadOnlyClient,
)
from app.data.models import Instrument, MarketRecord
from app.data.repositories import DuplicateRecord, MarketRepository
from app.domain.contracts import MarketQuote
from app.domain.enums import Timeframe


@dataclass(frozen=True, slots=True)
class PersistenceResult:
    inserted: int
    duplicates: int


@dataclass(frozen=True, slots=True)
class BarGapCandidate:
    previous_open_utc: datetime
    next_open_utc: datetime
    missing_intervals: int


@dataclass(frozen=True, slots=True)
class HistoryIngestionReport:
    instrument: str
    timeframe: Timeframe
    requested_max_bars: int
    terminal_max_bars: int | None
    returned_bars: int
    inserted_bars: int
    duplicate_bars: int
    oldest_open_time_utc: datetime | None
    newest_open_time_utc: datetime | None
    limit_reached: bool
    quality_flagged_bars: int
    gap_candidates: tuple[BarGapCandidate, ...]


_TIMEFRAME_INTERVALS = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(days=7),
}


def quote_is_stale(
    quote: MarketQuote,
    *,
    now_utc: datetime | None = None,
    max_age: timedelta = timedelta(seconds=10),
) -> bool:
    """Return true for old or future-dated quotes; never silently refresh timestamps."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() != timezone.utc.utcoffset(now):
        raise ValueError("now_utc must be UTC-aware")
    if max_age <= timedelta(0):
        raise ValueError("max_age must be positive")
    age = now - quote.observed_at_utc
    return age < timedelta(0) or age > max_age


def find_bar_gap_candidates(
    bars: Sequence[Mt5Bar], *, expected_interval: timedelta
) -> tuple[BarGapCandidate, ...]:
    """Report interval gaps as candidates; broker trading sessions must be considered separately."""
    if expected_interval <= timedelta(0):
        raise ValueError("expected_interval must be positive")
    ordered = sorted(bars, key=lambda item: item.open_time_utc)
    gaps: list[BarGapCandidate] = []
    for previous, current in zip(ordered, ordered[1:], strict=False):
        delta = current.open_time_utc - previous.open_time_utc
        if delta > expected_interval:
            missing = max(1, int(delta / expected_interval) - 1)
            gaps.append(
                BarGapCandidate(
                    previous_open_utc=previous.open_time_utc,
                    next_open_utc=current.open_time_utc,
                    missing_intervals=missing,
                )
            )
    return tuple(gaps)


def persist_symbol_metadata(
    session: Session,
    metadata: BrokerSymbolMetadata,
    *,
    now_utc: datetime | None = None,
) -> Instrument:
    """Store the broker-discovered current contract specification, without guessing asset class."""
    now = now_utc or datetime.now(timezone.utc)
    row = session.scalar(
        select(Instrument).where(Instrument.internal_symbol == metadata.symbol)
    )
    if row is None:
        row = Instrument(
            internal_symbol=metadata.symbol,
            broker_symbol=metadata.symbol,
            asset_class="unknown",
            base_currency=metadata.base_currency,
            quote_currency=metadata.profit_currency,
            contract_spec=metadata.to_record(),
            effective_from_utc=now,
        )
        session.add(row)
    else:
        row.broker_symbol = metadata.symbol
        row.base_currency = metadata.base_currency
        row.quote_currency = metadata.profit_currency
        row.contract_spec = metadata.to_record()
    session.flush()
    return row


def persist_bars(session: Session, bars: Sequence[Mt5Bar]) -> PersistenceResult:
    """Append broker bars idempotently; existing revisions are never overwritten."""
    repository = MarketRepository(session)
    inserted = 0
    duplicates = 0
    for bar in bars:
        key = f"mt5:{bar.instrument}:{bar.timeframe.value}:{bar.open_time_utc.isoformat()}"
        record = MarketRecord(
            record_key=key,
            revision_no=1,
            record_kind="bar",
            instrument=bar.instrument,
            timeframe=bar.timeframe.value,
            event_time_utc=bar.open_time_utc,
            available_at_utc=bar.available_at_utc,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.real_volume,
            source="MetaTrader5",
            quality_flags=list(bar.quality_flags),
        )
        try:
            repository.append_revision(record)
            inserted += 1
        except DuplicateRecord:
            duplicates += 1
    return PersistenceResult(inserted=inserted, duplicates=duplicates)


def ingest_available_history(
    session: Session,
    client: Mt5ReadOnlyClient,
    symbol: str,
    timeframe: Timeframe,
    *,
    max_bars: int = 1_000_000,
) -> HistoryIngestionReport:
    """Fetch and persist the maximum bounded history exposed by the connected terminal.

    The caller owns the SQLAlchemy transaction and must commit or roll back.
    """
    metadata = client.symbol_metadata(symbol)
    batch: HistoryBatch = client.available_history(
        symbol, timeframe, max_bars=max_bars
    )
    persist_symbol_metadata(session, metadata)
    persistence = persist_bars(session, batch.bars)
    gaps = find_bar_gap_candidates(
        batch.bars, expected_interval=_TIMEFRAME_INTERVALS[timeframe]
    )
    return HistoryIngestionReport(
        instrument=symbol,
        timeframe=timeframe,
        requested_max_bars=batch.requested_max_bars,
        terminal_max_bars=batch.terminal_max_bars,
        returned_bars=len(batch.bars),
        inserted_bars=persistence.inserted,
        duplicate_bars=persistence.duplicates,
        oldest_open_time_utc=batch.oldest_open_time_utc,
        newest_open_time_utc=batch.newest_open_time_utc,
        limit_reached=batch.limit_reached,
        quality_flagged_bars=sum(bool(bar.quality_flags) for bar in batch.bars),
        gap_candidates=gaps,
    )
