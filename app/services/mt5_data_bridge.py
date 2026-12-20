"""Persistence and quality helpers for the read-only MT5 data bridge."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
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
    rejected: int = 0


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
    rejected_bars: int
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
    now = now_utc or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() != UTC.utcoffset(now):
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
    now = now_utc or datetime.now(UTC)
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


def persist_bars(
    session: Session,
    bars: Sequence[Mt5Bar],
    *,
    batch_size: int = 500,
) -> PersistenceResult:
    """Append bars in bounded batches; conflicts are counted and never overwritten."""
    if not 1 <= batch_size <= 10_000:
        raise ValueError("batch_size must be between 1 and 10000")
    inserted = 0
    duplicates = 0
    rejected = 0
    persistable = []
    for bar in bars:
        if bar.high < bar.low:
            rejected += 1
        else:
            persistable.append(bar)
    dialect = session.get_bind().dialect.name
    for offset in range(0, len(persistable), batch_size):
        batch = persistable[offset : offset + batch_size]
        rows = [
            {
                "record_key": (
                    f"mt5:{bar.instrument}:{bar.timeframe.value}:"
                    f"{bar.open_time_utc.isoformat()}"
                ),
                "revision_no": 1,
                "record_kind": "bar",
                "instrument": bar.instrument,
                "timeframe": bar.timeframe.value,
                "event_time_utc": bar.open_time_utc,
                "available_at_utc": bar.available_at_utc,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.real_volume,
                "tick_volume": bar.tick_volume,
                "spread_points": bar.spread_points,
                "source": "MetaTrader5",
                "quality_flags": list(bar.quality_flags),
            }
            for bar in batch
        ]
        if dialect == "postgresql":
            statement = pg_insert(MarketRecord).values(rows).on_conflict_do_nothing(
                constraint="uq_market_record_revision"
            )
            result = session.execute(statement)
            count = result.rowcount or 0
        elif dialect == "sqlite":
            statement = sqlite_insert(MarketRecord).values(rows).on_conflict_do_nothing(
                index_elements=["record_key", "revision_no"]
            )
            result = session.execute(statement)
            count = result.rowcount or 0
        else:
            repository = MarketRepository(session)
            count = 0
            for values in rows:
                try:
                    repository.append_revision(MarketRecord(**values))
                    count += 1
                except DuplicateRecord:
                    continue
        inserted += count
        duplicates += len(batch) - count
    return PersistenceResult(
        inserted=inserted, duplicates=duplicates, rejected=rejected
    )


def ingest_available_history(
    session: Session,
    client: Mt5ReadOnlyClient,
    symbol: str,
    timeframe: Timeframe,
    *,
    max_bars: int = 2_000_000,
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
        rejected_bars=persistence.rejected,
        oldest_open_time_utc=batch.oldest_open_time_utc,
        newest_open_time_utc=batch.newest_open_time_utc,
        limit_reached=batch.limit_reached,
        quality_flagged_bars=sum(bool(bar.quality_flags) for bar in batch.bars),
        gap_candidates=gaps,
    )


def persist_quote(
    session: Session,
    quote: MarketQuote,
    *,
    received_at_utc: datetime | None = None,
    max_age: timedelta = timedelta(seconds=10),
) -> PersistenceResult:
    """Append one quote snapshot, preserving stale status and rejecting future event times."""
    received_at = received_at_utc or datetime.now(UTC)
    if received_at.tzinfo is None or received_at.utcoffset() != UTC.utcoffset(received_at):
        raise ValueError("received_at_utc must be UTC-aware")
    if quote.observed_at_utc > received_at:
        raise ValueError("future-dated quotes cannot be persisted")
    flags = (
        ["STALE_QUOTE"]
        if quote_is_stale(quote, now_utc=received_at, max_age=max_age)
        else []
    )
    values = {
        "record_key": f"mt5:{quote.instrument}:tick:{quote.observed_at_utc.isoformat()}",
        "revision_no": 1,
        "record_kind": "tick",
        "instrument": quote.instrument,
        "event_time_utc": quote.observed_at_utc,
        "available_at_utc": received_at,
        "bid": quote.bid,
        "ask": quote.ask,
        "source": quote.source,
        "quality_flags": flags,
    }
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(MarketRecord).values(values).on_conflict_do_nothing(
            constraint="uq_market_record_revision"
        )
        result = session.execute(statement)
        inserted = result.rowcount or 0
    elif dialect == "sqlite":
        statement = sqlite_insert(MarketRecord).values(values).on_conflict_do_nothing(
            index_elements=["record_key", "revision_no"]
        )
        result = session.execute(statement)
        inserted = result.rowcount or 0
    else:
        try:
            MarketRepository(session).append_revision(MarketRecord(**values))
            inserted = 1
        except DuplicateRecord:
            inserted = 0
    return PersistenceResult(
        inserted=inserted,
        duplicates=1 - inserted,
        rejected=0,
    )
