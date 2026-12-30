"""Persistence and quality helpers for the read-only MT5 data bridge."""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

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
from app.data.models import Instrument, InstrumentContractRevision, MarketRecord
from app.data.point_in_time import active_market_record_key_filter
from app.data.repositories import DuplicateRecord, MarketRepository
from app.domain.contracts import MarketQuote
from app.domain.enums import Timeframe


def _utc_datetime(value: datetime) -> datetime:
    """Normalize a persisted timestamp for comparison across DB dialects."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class PersistenceResult:
    inserted: int
    duplicates: int
    rejected: int = 0
    revised: int = 0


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
    revised_bars: int
    duplicate_bars: int
    rejected_bars: int
    oldest_open_time_utc: datetime | None
    newest_open_time_utc: datetime | None
    limit_reached: bool
    quality_flagged_bars: int
    gap_candidates: tuple[BarGapCandidate, ...]
    collection_run_id: str | None = None
    collection_started_at_utc: datetime | None = None
    collection_finished_at_utc: datetime | None = None
    collection_duration_ms: int | None = None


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


def _contract_metadata_sha256(
    *,
    broker_symbol: str | None,
    base_currency: str | None,
    quote_currency: str | None,
    contract_spec: dict[str, Any],
) -> str:
    payload = {
        "broker_symbol": broker_symbol,
        "base_currency": base_currency,
        "quote_currency": quote_currency,
        "contract_spec": contract_spec,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def persist_symbol_metadata(
    session: Session,
    metadata: BrokerSymbolMetadata,
    *,
    now_utc: datetime | None = None,
) -> Instrument:
    """Persist the current symbol snapshot and append a revision when broker metadata changes."""
    now = now_utc or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() != UTC.utcoffset(now):
        raise ValueError("now_utc must be UTC-aware")
    if not metadata.symbol or metadata.symbol.strip() != metadata.symbol:
        raise ValueError("broker symbol must be non-empty and normalized")

    contract_spec = metadata.to_record()
    contract_hash = _contract_metadata_sha256(
        broker_symbol=metadata.symbol,
        base_currency=metadata.base_currency,
        quote_currency=metadata.profit_currency,
        contract_spec=contract_spec,
    )
    row = session.scalar(select(Instrument).where(Instrument.internal_symbol == metadata.symbol))
    if row is None:
        row = Instrument(
            internal_symbol=metadata.symbol,
            broker_symbol=metadata.symbol,
            asset_class="unknown",
            base_currency=metadata.base_currency,
            quote_currency=metadata.profit_currency,
            contract_spec=contract_spec,
            effective_from_utc=now,
        )
        session.add(row)
        session.flush()

    latest = session.scalar(
        select(InstrumentContractRevision)
        .where(InstrumentContractRevision.instrument_id == row.id)
        .order_by(InstrumentContractRevision.revision_no.desc())
        .limit(1)
    )
    if latest is None:
        revision_no = 1
    else:
        latest_hash = latest.contract_sha256 or _contract_metadata_sha256(
            broker_symbol=latest.broker_symbol,
            base_currency=latest.base_currency,
            quote_currency=latest.quote_currency,
            contract_spec=latest.contract_spec,
        )
        if latest_hash == contract_hash:
            row.broker_symbol = metadata.symbol
            row.base_currency = metadata.base_currency
            row.quote_currency = metadata.profit_currency
            row.contract_spec = contract_spec
            session.flush()
            return row

        latest_observed_at = latest.observed_at_utc
        if latest_observed_at.tzinfo is None:
            latest_observed_at = latest_observed_at.replace(tzinfo=UTC)
        else:
            latest_observed_at = latest_observed_at.astimezone(UTC)
        if now <= latest_observed_at:
            raise ValueError(
                "changed broker contract metadata must have a later UTC observation time"
            )
        revision_no = latest.revision_no + 1

    session.add(
        InstrumentContractRevision(
            instrument_id=row.id,
            revision_no=revision_no,
            broker_symbol=metadata.symbol,
            base_currency=metadata.base_currency,
            quote_currency=metadata.profit_currency,
            contract_spec=contract_spec,
            contract_sha256=contract_hash,
            observed_at_utc=now,
            recorded_at_utc=now,
            source="MetaTrader5",
        )
    )
    row.broker_symbol = metadata.symbol
    row.base_currency = metadata.base_currency
    row.quote_currency = metadata.profit_currency
    row.contract_spec = contract_spec
    session.flush()
    return row


def get_instrument_contract_as_of(
    session: Session,
    internal_symbol: str,
    *,
    as_of_utc: datetime,
) -> InstrumentContractRevision | None:
    """Return the newest broker contract snapshot known by the requested UTC boundary."""
    if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
        raise ValueError("as_of_utc must be UTC-aware")
    return session.scalar(
        select(InstrumentContractRevision)
        .join(Instrument, Instrument.id == InstrumentContractRevision.instrument_id)
        .where(
            Instrument.internal_symbol == internal_symbol,
            InstrumentContractRevision.observed_at_utc <= as_of_utc,
        )
        .order_by(
            InstrumentContractRevision.observed_at_utc.desc(),
            InstrumentContractRevision.revision_no.desc(),
        )
        .limit(1)
    )


def persist_bars(
    session: Session,
    bars: Sequence[Mt5Bar],
    *,
    batch_size: int = 500,
) -> PersistenceResult:
    """Append immutable closed-bar revisions; never overwrite a prior snapshot."""
    if not 1 <= batch_size <= 10_000:
        raise ValueError("batch_size must be between 1 and 10000")
    inserted = 0
    revised = 0
    duplicates = 0
    rejected = 0
    persistable: list[Mt5Bar] = []
    for bar in bars:
        if bar.quality_flags:
            rejected += 1
        else:
            persistable.append(bar)

    dialect = session.get_bind().dialect.name
    for offset in range(0, len(persistable), batch_size):
        batch = persistable[offset : offset + batch_size]
        keys = [
            f"mt5:{bar.instrument}:{bar.timeframe.value}:{bar.open_time_utc.isoformat()}"
            for bar in batch
        ]
        repair_keys = [key.replace("mt5:", "mt5:utc-repair-v1:", 1) for key in keys]
        existing_rows = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key.in_(set(keys + repair_keys)))
            .order_by(MarketRecord.revision_no)
        ).all()
        latest_by_key: dict[str, MarketRecord] = {}
        for record in existing_rows:
            latest_by_key[record.record_key] = record

        rows: list[dict[str, Any]] = []
        row_revision_kinds: dict[tuple[str, int], str] = {}
        seen_keys: set[str] = set()
        for bar, canonical_key in zip(batch, keys, strict=True):
            repair_key = canonical_key.replace("mt5:", "mt5:utc-repair-v1:", 1)
            repaired_latest = latest_by_key.get(repair_key)
            if (
                repaired_latest is not None
                and _utc_datetime(repaired_latest.event_time_utc) == bar.open_time_utc

            ):
                record_key = repair_key
            else:
                record_key = canonical_key
            if record_key in seen_keys:
                duplicates += 1
                continue
            seen_keys.add(record_key)
            latest = latest_by_key.get(record_key)
            if latest is not None:
                same_payload = (
                    latest.open == bar.open
                    and latest.high == bar.high
                    and latest.low == bar.low
                    and latest.close == bar.close
                    and latest.volume == bar.real_volume
                    and latest.tick_volume == bar.tick_volume
                    and latest.spread_points == bar.spread_points
                )
                latest_metadata = dict(latest.source_metadata or {})
                already_marked_closed = latest_metadata.get("bar_status") == "closed"
                was_timestamp_superseded = latest_metadata.get("timestamp_superseded") is True
                if same_payload and already_marked_closed and not was_timestamp_superseded:
                    duplicates += 1
                    continue
                revision_no = latest.revision_no + 1
                if was_timestamp_superseded:
                    revision_reason = "post_timestamp_repair_reingest"
                else:
                    revision_reason = (
                        "closed_bar_reconciliation" if same_payload else "broker_correction"
                    )
            else:
                revision_no = 1
                revision_reason = "initial_ingest"

            source_metadata = {
                "source_time_epoch": bar.source_time_epoch,
                "broker_open_time": (
                    bar.broker_open_time.isoformat() if bar.broker_open_time else None
                ),
                "broker_timezone": bar.broker_timezone,
                "bar_status": "closed",
                "revision_reason": revision_reason,
            }
            if record_key.startswith("mt5:utc-repair-v1:") and latest is not None:
                for provenance_key in (
                    "timestamp_policy",
                    "timestamp_correction",
                    "timestamp_corrected_from_record_key",
                    "corrected_record_key",
                    "corrected_event_time_utc",
                    "timestamp_corrected_at_utc",
                    "original_event_time_utc",
                    "original_available_at_utc",
                ):
                    if provenance_key in (latest.source_metadata or {}):
                        source_metadata[provenance_key] = latest.source_metadata[provenance_key]

            values = {
                "record_key": record_key,
                "revision_no": revision_no,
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
                "source_metadata": source_metadata,
            }
            rows.append(values)
            row_revision_kinds[(record_key, revision_no)] = (
                "revised" if revision_no > 1 else "inserted"
            )

        if not rows:
            continue
        if dialect == "postgresql":
            statement: Any = (
                pg_insert(MarketRecord)
                .values(rows)
                .on_conflict_do_nothing(constraint="uq_market_record_revision")
                .returning(MarketRecord.record_key, MarketRecord.revision_no)
            )
            result: Any = session.execute(statement)
            inserted_rows = result.fetchall()
        elif dialect == "sqlite":
            statement = (
                sqlite_insert(MarketRecord)
                .values(rows)
                .on_conflict_do_nothing(index_elements=["record_key", "revision_no"])
                .returning(MarketRecord.record_key, MarketRecord.revision_no)
            )
            result = session.execute(statement)
            inserted_rows = result.fetchall()
        else:
            inserted_rows = []
            repository = MarketRepository(session)
            for values in rows:
                try:
                    repository.append_revision(MarketRecord(**values))
                    inserted_rows.append((values["record_key"], values["revision_no"]))
                except DuplicateRecord:
                    continue

        inserted_keys = {(row[0], row[1]) for row in inserted_rows}
        for key, revision_no in inserted_keys:
            if row_revision_kinds[(key, revision_no)] == "revised":
                revised += 1
            else:
                inserted += 1
        duplicates += len(rows) - len(inserted_keys)

    return PersistenceResult(
        inserted=inserted,
        duplicates=duplicates,
        rejected=rejected,
        revised=revised,
    )


def _validate_history_batch(
    symbol: str,
    timeframe: Timeframe,
    metadata: BrokerSymbolMetadata,
    batch: HistoryBatch,
    *,
    expected_max_bars: int | None = None,
) -> None:
    """Fail closed if the broker metadata, batch envelope or bar rows disagree."""
    if not isinstance(metadata, BrokerSymbolMetadata):
        raise ValueError("broker metadata response has an invalid type")
    if not isinstance(batch, HistoryBatch):
        raise ValueError("history response has an invalid batch type")
    if metadata.symbol != symbol:
        raise ValueError("broker metadata symbol does not match requested symbol")
    if batch.instrument != symbol:
        raise ValueError("history batch instrument does not match requested symbol")
    if batch.timeframe is not timeframe:
        raise ValueError("history batch timeframe does not match requested timeframe")
    if not 1 <= batch.requested_max_bars <= 2_000_000:
        raise ValueError("history batch contains an invalid requested bar limit")
    if expected_max_bars is not None and batch.requested_max_bars != expected_max_bars:
        raise ValueError("history batch requested limit does not match the caller request")
    if len(batch.bars) > batch.requested_max_bars:
        raise ValueError("history batch contains more bars than its requested limit")
    if batch.terminal_max_bars is not None and batch.terminal_max_bars < 1:
        raise ValueError("history batch contains an invalid terminal bar limit")

    previous_open: datetime | None = None
    for bar in batch.bars:
        if bar.instrument != symbol or bar.timeframe is not timeframe:
            raise ValueError("history bar identity does not match its batch envelope")
        for field_name, value in (
            ("open_time_utc", bar.open_time_utc),
            ("available_at_utc", bar.available_at_utc),
        ):
            if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
                raise ValueError(f"history bar {field_name} must be UTC-aware")
        if bar.open_time_utc > bar.available_at_utc:
            raise ValueError("history bar open time cannot be later than its availability time")
        if previous_open is not None and bar.open_time_utc <= previous_open:
            raise ValueError("history batch bars must be strictly chronological and unique")
        previous_open = bar.open_time_utc


def fetch_available_history(
    client: Mt5ReadOnlyClient,
    symbol: str,
    timeframe: Timeframe,
    *,
    max_bars: int = 2_000_000,
) -> tuple[BrokerSymbolMetadata, HistoryBatch]:
    """Fetch broker metadata and history without opening or touching a DB session."""
    if not 1 <= max_bars <= 2_000_000:
        raise ValueError("max_bars must be between 1 and 2000000")
    metadata = client.symbol_metadata(symbol)
    batch = client.available_history(symbol, timeframe, max_bars=max_bars)
    _validate_history_batch(
        symbol,
        timeframe,
        metadata,
        batch,
        expected_max_bars=max_bars,
    )
    return metadata, batch


def persist_history_batch(
    session: Session,
    symbol: str,
    timeframe: Timeframe,
    metadata: BrokerSymbolMetadata,
    batch: HistoryBatch,
) -> HistoryIngestionReport:
    """Persist a previously fetched broker batch; performs no MT5/network calls."""
    _validate_history_batch(symbol, timeframe, metadata, batch)
    persist_symbol_metadata(session, metadata)
    persistence = persist_bars(session, batch.bars)
    gaps = find_bar_gap_candidates(batch.bars, expected_interval=_TIMEFRAME_INTERVALS[timeframe])
    return HistoryIngestionReport(
        instrument=symbol,
        timeframe=timeframe,
        requested_max_bars=batch.requested_max_bars,
        terminal_max_bars=batch.terminal_max_bars,
        returned_bars=len(batch.bars),
        inserted_bars=persistence.inserted,
        revised_bars=persistence.revised,
        duplicate_bars=persistence.duplicates,
        rejected_bars=persistence.rejected,
        oldest_open_time_utc=batch.oldest_open_time_utc,
        newest_open_time_utc=batch.newest_open_time_utc,
        limit_reached=batch.limit_reached,
        quality_flagged_bars=sum(bool(bar.quality_flags) for bar in batch.bars),
        gap_candidates=gaps,
    )


def ingest_available_history(
    session: Session,
    client: Mt5ReadOnlyClient,
    symbol: str,
    timeframe: Timeframe,
    *,
    max_bars: int = 2_000_000,
) -> HistoryIngestionReport:
    """Fetch and persist one bounded history batch.

    The caller owns the SQLAlchemy transaction and must commit or roll back.
    """
    metadata, batch = fetch_available_history(
        client,
        symbol,
        timeframe,
        max_bars=max_bars,
    )
    return persist_history_batch(session, symbol, timeframe, metadata, batch)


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
    flags = ["STALE_QUOTE"] if quote_is_stale(quote, now_utc=received_at, max_age=max_age) else []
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
        "source_metadata": {
            "source_time_epoch_ms": quote.source_time_epoch_ms,
            "broker_timezone": quote.broker_timezone,
            "broker_time": quote.broker_time.isoformat() if quote.broker_time else None,
        },
    }
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement: Any = (
            pg_insert(MarketRecord)
            .values(values)
            .on_conflict_do_nothing(constraint="uq_market_record_revision")
            .returning(MarketRecord.record_key)
        )
        result: Any = session.execute(statement)
        # Use returned rows instead of rowcount, which can be -1 with psycopg.
        inserted = len(result.fetchall())
    elif dialect == "sqlite":
        statement = (
            sqlite_insert(MarketRecord)
            .values(values)
            .on_conflict_do_nothing(index_elements=["record_key", "revision_no"])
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


@dataclass(frozen=True, slots=True)
class CsvExportReport:
    output_path: str
    rows_exported: int
    oldest_open_time_utc: datetime | None
    newest_open_time_utc: datetime | None


def export_bars_csv(
    session: Session,
    instrument: str,
    timeframe: Timeframe,
    output_path: str | Path,
    *,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    overwrite: bool = False,
) -> CsvExportReport:
    """Stream persisted bars to an atomic CSV export without loading the full result set."""
    if not instrument.strip():
        raise ValueError("instrument must not be empty")
    for name, value in (("start_utc", start_utc), ("end_utc", end_utc)):
        if value is not None and (
            value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value)
        ):
            raise ValueError(f"{name} must be UTC-aware")
    if start_utc is not None and end_utc is not None and start_utc >= end_utc:
        raise ValueError("start_utc must be earlier than end_utc")
    destination = Path(output_path)
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    statement = (
        select(MarketRecord)
        .where(
            active_market_record_key_filter(),
            MarketRecord.record_kind == "bar",
            MarketRecord.instrument == instrument,
            MarketRecord.timeframe == timeframe.value,
        )
        .order_by(MarketRecord.event_time_utc, MarketRecord.revision_no)
    )
    if start_utc is not None:
        statement = statement.where(MarketRecord.event_time_utc >= start_utc)
    if end_utc is not None:
        statement = statement.where(MarketRecord.event_time_utc <= end_utc)
    fields = (
        "record_key",
        "revision_no",
        "instrument",
        "timeframe",
        "event_time_utc",
        "available_at_utc",
        "open",
        "high",
        "low",
        "close",
        "real_volume",
        "tick_volume",
        "spread_points",
        "source",
        "quality_flags",
        "source_metadata",
    )
    rows_exported = 0
    oldest: datetime | None = None
    newest: datetime | None = None
    try:
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for record in session.scalars(statement).yield_per(1000):
                event_time = record.event_time_utc
                if event_time.tzinfo is None:
                    event_time = event_time.replace(tzinfo=UTC)
                else:
                    event_time = event_time.astimezone(UTC)
                available_at = record.available_at_utc
                if available_at.tzinfo is None:
                    available_at = available_at.replace(tzinfo=UTC)
                else:
                    available_at = available_at.astimezone(UTC)
                oldest = oldest or event_time
                newest = event_time
                writer.writerow(
                    {
                        "record_key": record.record_key,
                        "revision_no": record.revision_no,
                        "instrument": record.instrument,
                        "timeframe": record.timeframe,
                        "event_time_utc": event_time.isoformat(),
                        "available_at_utc": available_at.isoformat(),
                        "open": str(record.open) if record.open is not None else "",
                        "high": str(record.high) if record.high is not None else "",
                        "low": str(record.low) if record.low is not None else "",
                        "close": str(record.close) if record.close is not None else "",
                        "real_volume": str(record.volume) if record.volume is not None else "",
                        "tick_volume": record.tick_volume,
                        "spread_points": record.spread_points,
                        "source": record.source,
                        "quality_flags": json.dumps(record.quality_flags or []),
                        "source_metadata": json.dumps(record.source_metadata or {}, sort_keys=True),
                    }
                )
                rows_exported += 1
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return CsvExportReport(
        output_path=str(destination),
        rows_exported=rows_exported,
        oldest_open_time_utc=oldest,
        newest_open_time_utc=newest,
    )
