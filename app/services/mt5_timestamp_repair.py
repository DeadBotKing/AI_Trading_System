"""Append-only repair of MT5 bars ingested under the legacy broker-wall-time policy."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models import MarketRecord
from app.data.repositories import MarketRepository


@dataclass(frozen=True, slots=True)
class Mt5TimestampRepairReport:
    applied: bool
    scanned_records: int
    candidates: int
    corrected_records: int
    superseded_records: int
    already_correct: int
    already_superseded: int
    skipped: int
    samples: tuple[dict[str, Any], ...] = field(default_factory=tuple)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _legacy_wall_epoch_to_utc(epoch: float, timezone_name: str) -> datetime | None:
    """Reproduce the pre-Phase-02 conversion solely to identify affected rows."""
    try:
        zone = ZoneInfo(timezone_name)
        broker_wall = datetime.fromtimestamp(epoch, tz=UTC).replace(tzinfo=None)
    except (KeyError, OverflowError, OSError, TypeError, ValueError):
        return None
    candidate0 = broker_wall.replace(tzinfo=zone, fold=0)
    candidate1 = broker_wall.replace(tzinfo=zone, fold=1)
    roundtrip0 = candidate0.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    roundtrip1 = candidate1.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    valid0 = roundtrip0 == broker_wall
    valid1 = roundtrip1 == broker_wall
    if not valid0 and not valid1:
        return None
    if valid0 and valid1 and candidate0.utcoffset() != candidate1.utcoffset():
        return None
    return (candidate0 if valid0 else candidate1).astimezone(UTC)


def _same_payload(left: MarketRecord, right: MarketRecord) -> bool:
    if (
        left.record_kind != "bar"
        or right.record_kind != "bar"
        or left.source != "MetaTrader5"
        or right.source != "MetaTrader5"
        or _utc(left.event_time_utc) != _utc(right.event_time_utc)
    ):
        return False
    if left.instrument != right.instrument or left.timeframe != right.timeframe:
        return False
    if left.record_kind == "tick":
        return left.bid == right.bid and left.ask == right.ask
    return all(
        getattr(left, field_name) == getattr(right, field_name)
        for field_name in (
            "open",
            "high",
            "low",
            "close",
            "volume",
            "tick_volume",
            "spread_points",
        )
    )


def reconcile_legacy_mt5_timestamps(
    session: Session,
    *,
    apply: bool = False,
    now_utc: datetime | None = None,
    limit: int = 100_000,
) -> Mt5TimestampRepairReport:
    """Dry-run or append corrected UTC bars and supersession markers.

    The operation never updates/deletes existing MarketRecord rows. A corrected
    row receives its own canonical UTC record key and a new ingestion time. The
    old logical key receives a new immutable revision marked timestamp_superseded;
    all point-in-time, dashboard and CSV consumers exclude any key carrying that
    marker. One caller-owned transaction should wrap the complete operation.
    """
    if not 1 <= limit <= 1_000_000:
        raise ValueError("limit must be between 1 and 1000000")
    now = now_utc or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() != UTC.utcoffset(now):
        raise ValueError("now_utc must be UTC-aware")
    now = now.astimezone(UTC)

    latest = (
        select(
            MarketRecord.record_key,
            func.max(MarketRecord.revision_no).label("revision_no"),
        )
        .where(
            MarketRecord.record_kind.in_(("bar", "tick")),
            MarketRecord.source == "MetaTrader5",
        )
        .group_by(MarketRecord.record_key)
        .subquery()
    )
    rows = session.scalars(
        select(MarketRecord)
        .join(
            latest,
            (MarketRecord.record_key == latest.c.record_key)
            & (MarketRecord.revision_no == latest.c.revision_no),
        )
        .where(
            MarketRecord.record_kind.in_(("bar", "tick")),
            MarketRecord.source == "MetaTrader5",
        )
        .order_by(MarketRecord.event_time_utc, MarketRecord.record_key)
        .limit(limit)
    ).all()

    candidates = corrected = superseded = already_correct = already_superseded = skipped = 0
    samples: list[dict[str, Any]] = []
    repository = MarketRepository(session)

    for old in rows:
        metadata = dict(old.source_metadata or {})
        if metadata.get("timestamp_superseded") is True:
            already_superseded += 1
            continue
        if old.record_kind == "bar":
            if metadata.get("bar_status") != "closed" or not old.timeframe:
                skipped += 1
                continue
            raw_epoch = metadata.get("source_time_epoch")
            if isinstance(raw_epoch, bool) or not isinstance(raw_epoch, (int, float)):
                skipped += 1
                continue
            epoch = float(raw_epoch)
        elif old.record_kind == "tick":
            raw_epoch_ms = metadata.get("source_time_epoch_ms")
            if isinstance(raw_epoch_ms, bool) or not isinstance(raw_epoch_ms, (int, float)):
                skipped += 1
                continue
            epoch = float(raw_epoch_ms) / 1000.0
        else:
            skipped += 1
            continue
        timezone_name = metadata.get("broker_timezone")
        if not math.isfinite(epoch) or not isinstance(timezone_name, str) or not timezone_name:
            skipped += 1
            continue
        try:
            zone = ZoneInfo(timezone_name)
            corrected_event = datetime.fromtimestamp(epoch, tz=UTC)
        except (KeyError, OverflowError, OSError, TypeError, ValueError):
            skipped += 1
            continue
        old_event = _utc(old.event_time_utc)
        legacy_event = _legacy_wall_epoch_to_utc(epoch, timezone_name)
        if old_event == corrected_event:
            already_correct += 1
            continue
        # Only repair rows that exactly match the old conversion algorithm.
        # Unknown timestamp transformations are reported, never guessed.
        if legacy_event is None or old_event != legacy_event:
            skipped += 1
            continue
        if old_event > now or corrected_event > now:
            skipped += 1
            continue

        corrected_key = (
            f"mt5:{old.instrument}:{old.timeframe}:{corrected_event.isoformat()}"
            if old.record_kind == "bar"
            else f"mt5:{old.instrument}:tick:{corrected_event.isoformat()}"
        )
        target = session.scalar(
            select(MarketRecord)
            .where(MarketRecord.record_key == corrected_key)
            .order_by(MarketRecord.revision_no.desc())
            .limit(1)
        )
        if target is not None and (
            target.source_metadata or {}
        ).get("timestamp_superseded") is True:
            skipped += 1
            continue
        if target is not None and not _same_payload(old, target):
            skipped += 1
            continue

        candidates += 1
        if len(samples) < 20:
            samples.append(
                {
                    "source_record_key": old.record_key,
                    "corrected_record_key": corrected_key,
                    "old_event_time_utc": old_event.isoformat(),
                    "corrected_event_time_utc": corrected_event.isoformat(),
                    "broker_timezone": timezone_name,
                    "record_kind": old.record_kind,
                }
            )
        if not apply:
            continue

        if target is None:
            corrected_metadata = dict(metadata)
            corrected_metadata.update(
                {
                    "timestamp_policy": "mt5_utc_epoch_v1",
                    "timestamp_correction": "legacy_broker_wall_time_reinterpretation",
                    "timestamp_corrected_from_record_key": old.record_key,
                    "timestamp_corrected_at_utc": now.isoformat(),
                    "original_event_time_utc": old_event.isoformat(),
                    "original_available_at_utc": _utc(old.available_at_utc).isoformat(),
                    "revision_reason": "legacy_timestamp_correction",
                }
            )
            if old.record_kind == "bar":
                corrected_metadata["broker_open_time"] = (
                    corrected_event.astimezone(zone).isoformat()
                )
                corrected_metadata["bar_status"] = "closed"
            else:
                corrected_metadata["broker_time"] = corrected_event.astimezone(zone).isoformat()
            corrected_row = MarketRecord(
                record_key=corrected_key,
                revision_no=1,
                record_kind=old.record_kind,
                instrument=old.instrument,
                timeframe=old.timeframe,
                event_time_utc=corrected_event,
                available_at_utc=now,
                bid=old.bid,
                ask=old.ask,
                open=old.open,
                high=old.high,
                low=old.low,
                close=old.close,
                volume=old.volume,
                tick_volume=old.tick_volume,
                spread_points=old.spread_points,
                source=old.source,
                quality_flags=list(old.quality_flags or []),
                source_metadata=corrected_metadata,
            )
            repository.append_revision(corrected_row)
            corrected += 1

        superseded_metadata = dict(metadata)
        superseded_metadata.update(
            {
                "timestamp_superseded": True,
                "superseded_by_record_key": corrected_key,
                "superseded_by_event_time_utc": corrected_event.isoformat(),
                "timestamp_correction_policy": "mt5_utc_epoch_v1",
                "timestamp_superseded_at_utc": now.isoformat(),
                "revision_reason": "legacy_timestamp_superseded",
            }
        )
        superseded_flags = list(old.quality_flags or [])
        if "MT5_LEGACY_TIMESTAMP_SUPERSEDED" not in superseded_flags:
            superseded_flags.append("MT5_LEGACY_TIMESTAMP_SUPERSEDED")
        marker = MarketRecord(
            record_key=old.record_key,
            revision_no=old.revision_no + 1,
            record_kind=old.record_kind,
            instrument=old.instrument,
            timeframe=old.timeframe,
            event_time_utc=old_event,
            available_at_utc=now,
            bid=old.bid,
            ask=old.ask,
            open=old.open,
            high=old.high,
            low=old.low,
            close=old.close,
            volume=old.volume,
            tick_volume=old.tick_volume,
            spread_points=old.spread_points,
            source=old.source,
            quality_flags=superseded_flags,
            source_metadata=superseded_metadata,
        )
        repository.append_revision(marker)
        superseded += 1

    return Mt5TimestampRepairReport(
        applied=apply,
        scanned_records=len(rows),
        candidates=candidates,
        corrected_records=corrected,
        superseded_records=superseded,
        already_correct=already_correct,
        already_superseded=already_superseded,
        skipped=skipped,
        samples=tuple(samples),
    )
