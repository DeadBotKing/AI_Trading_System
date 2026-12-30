"""Append-only repair of MT5 bars and ticks ingested under the legacy time policy."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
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
    skipped_by_reason: dict[str, int] = field(default_factory=dict)
    candidates_by_kind: dict[str, int] = field(default_factory=dict)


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
    candidate = broker_wall.replace(tzinfo=zone)
    roundtrip = candidate.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    if roundtrip != broker_wall:
        return None
    return candidate.astimezone(UTC)


def _canonical_record_key(record: MarketRecord, event_time_utc: datetime) -> str:
    """Build the only accepted MT5 key for a record identity and UTC event time."""
    if record.record_kind == "bar":
        if not record.timeframe:
            raise ValueError("bar timeframe is required for a canonical key")
        return f"mt5:{record.instrument}:{record.timeframe}:{event_time_utc.isoformat()}"
    if record.record_kind == "tick":
        return f"mt5:{record.instrument}:tick:{event_time_utc.isoformat()}"
    raise ValueError("unsupported MT5 record kind")


_INTRADAY_BAR_INTERVALS = {
    "M1": timedelta(minutes=1),
    "M5": timedelta(minutes=5),
    "M15": timedelta(minutes=15),
    "M30": timedelta(minutes=30),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
}


def _bar_is_proven_closed(
    record: MarketRecord, metadata: dict[str, Any], source_event_utc: datetime
) -> bool:
    """Require explicit closure or a conservative intraday availability boundary."""
    if record.record_kind != "bar" or not record.timeframe:
        return False
    status = metadata.get("bar_status")
    if status == "closed":
        return True
    if status is not None:
        return False
    interval = _INTRADAY_BAR_INTERVALS.get(record.timeframe)
    if interval is None:
        return False
    return _utc(record.available_at_utc) >= source_event_utc + interval


def _repair_record_key(record: MarketRecord, event_time_utc: datetime) -> str:
    """Build a collision-free key for a corrected record when its canonical key is occupied."""
    canonical = _canonical_record_key(record, event_time_utc)
    return canonical.replace("mt5:", "mt5:utc-repair-v1:", 1)


def _is_legacy_candidate(record: MarketRecord, now_utc: datetime) -> bool:
    """Return whether a row is proven to carry the exact legacy wall-time conversion."""
    metadata = dict(record.source_metadata or {})
    if metadata.get("timestamp_superseded") is True:
        return False
    if metadata.get("timestamp_policy") == "mt5_utc_epoch_v1":
        return False
    if record.record_kind == "bar" and not record.timeframe:
        return False
    if record.record_kind not in {"bar", "tick"}:
        return False
    source_event = _source_epoch_utc(record, metadata)
    timezone_name = metadata.get("broker_timezone")
    if source_event is None or not isinstance(timezone_name, str) or not timezone_name:
        return False
    old_event = _utc(record.event_time_utc)
    if old_event > now_utc or source_event > now_utc:
        return False
    try:
        if record.record_key != _canonical_record_key(record, old_event):
            return False
    except ValueError:
        return False
    if record.record_kind == "bar" and not _bar_is_proven_closed(record, metadata, source_event):
        return False
    legacy_event = _legacy_wall_epoch_to_utc(source_event.timestamp(), timezone_name)
    return legacy_event is not None and legacy_event == old_event and source_event != old_event


def _source_epoch_utc(record: MarketRecord, metadata: dict[str, Any]) -> datetime | None:
    """Decode the immutable MT5 source epoch without trusting policy metadata."""
    field_name = "source_time_epoch" if record.record_kind == "bar" else "source_time_epoch_ms"
    raw_epoch = metadata.get(field_name)
    if isinstance(raw_epoch, bool) or not isinstance(raw_epoch, (int, float)):
        return None
    epoch = float(raw_epoch) / (1000.0 if record.record_kind == "tick" else 1.0)
    if not math.isfinite(epoch):
        return None
    try:
        return datetime.fromtimestamp(epoch, tz=UTC)
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def _verified_utc_policy_record(
    record: MarketRecord, metadata: dict[str, Any], event_time_utc: datetime
) -> bool:
    """Verify policy, source epoch, record key and correction provenance together."""
    if metadata.get("timestamp_policy") != "mt5_utc_epoch_v1":
        return False
    if metadata.get("timestamp_correction") != "legacy_broker_wall_time_reinterpretation":
        return False
    if _source_epoch_utc(record, metadata) != event_time_utc:
        return False
    try:
        canonical_key = _canonical_record_key(record, event_time_utc)
        repair_key = _repair_record_key(record, event_time_utc)
        if record.record_key not in {canonical_key, repair_key}:
            return False
        original_event_raw = metadata.get("original_event_time_utc")
        if not isinstance(original_event_raw, str):
            return False
        original_event = _utc(datetime.fromisoformat(original_event_raw))
        source_key = metadata.get("timestamp_corrected_from_record_key")
        if source_key != _canonical_record_key(record, original_event):
            return False
    except (TypeError, ValueError):
        return False
    corrected_key = metadata.get("corrected_record_key")
    corrected_event_raw = metadata.get("corrected_event_time_utc")
    if corrected_key is not None and corrected_key != record.record_key:
        return False
    if corrected_event_raw is not None:
        if not isinstance(corrected_event_raw, str):
            return False
        try:
            if _utc(datetime.fromisoformat(corrected_event_raw)) != event_time_utc:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _same_payload(left: MarketRecord, right: MarketRecord) -> bool:
    if (
        left.record_kind != right.record_kind
        or left.source != "MetaTrader5"
        or right.source != "MetaTrader5"
        or left.instrument != right.instrument
    ):
        return False
    if left.record_kind == "tick":
        return left.bid == right.bid and left.ask == right.ask
    if left.record_kind != "bar" or left.timeframe != right.timeframe:
        return False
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
    """Dry-run or append corrected UTC bars/ticks and supersession markers.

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
    skipped_by_reason: dict[str, int] = {}
    candidates_by_kind: dict[str, int] = {}
    samples: list[dict[str, Any]] = []

    def skip(reason: str) -> None:
        nonlocal skipped
        skipped += 1
        skipped_by_reason[reason] = skipped_by_reason.get(reason, 0) + 1

    repository = MarketRepository(session)
    # Identify the complete proven legacy set before resolving corrected-key collisions.
    legacy_candidate_keys = {
        row.record_key for row in rows if _is_legacy_candidate(row, now)
    }

    for old in rows:
        metadata = dict(old.source_metadata or {})
        if metadata.get("timestamp_superseded") is True:
            already_superseded += 1
            continue
        old_event = _utc(old.event_time_utc)
        if metadata.get("timestamp_policy") == "mt5_utc_epoch_v1":
            if _verified_utc_policy_record(old, metadata, old_event):
                already_correct += 1
            else:
                skip("invalid_timestamp_policy_provenance")
            continue
        if old.record_kind == "bar":
            if not old.timeframe:
                skip("bar_not_closed_or_missing_timeframe")
                continue
        elif old.record_kind != "tick":
            skip("unsupported_record_kind")
            continue
        source_event = _source_epoch_utc(old, metadata)
        if source_event is None:
            skip(
                "bar_epoch_missing_or_invalid"
                if old.record_kind == "bar"
                else "tick_epoch_missing_or_invalid"
            )
            continue
        if old.record_kind == "bar" and not _bar_is_proven_closed(old, metadata, source_event):
            skip("bar_not_proven_closed_or_invalid_timeframe")
            continue
        timezone_name = metadata.get("broker_timezone")
        if not isinstance(timezone_name, str) or not timezone_name:
            skip("invalid_epoch_or_missing_broker_timezone")
            continue
        try:
            zone = ZoneInfo(timezone_name)
        except (KeyError, TypeError, ValueError):
            skip("invalid_broker_timezone_or_epoch")
            continue
        corrected_event = source_event
        if old_event == corrected_event:
            try:
                canonical_key = _canonical_record_key(old, old_event)
            except ValueError:
                skip("invalid_source_record_key")
                continue
            if old.record_key != canonical_key:
                skip("invalid_source_record_key")
                continue
            already_correct += 1
            continue
        try:
            if old.record_key != _canonical_record_key(old, old_event):
                skip("invalid_source_record_key")
                continue
        except ValueError:
            skip("invalid_source_record_key")
            continue
        epoch = corrected_event.timestamp()
        legacy_event = _legacy_wall_epoch_to_utc(epoch, timezone_name)
        # Only repair rows that exactly match the old conversion algorithm.
        # Unknown timestamp transformations are reported, never guessed.
        if legacy_event is None or old_event != legacy_event:
            skip("does_not_match_legacy_conversion")
            continue
        if old_event > now or corrected_event > now:
            skip("future_timestamp")
            continue

        canonical_key = _canonical_record_key(old, corrected_event)
        canonical_target = session.scalar(
            select(MarketRecord)
            .where(MarketRecord.record_key == canonical_key)
            .order_by(MarketRecord.revision_no.desc())
            .limit(1)
        )
        if (
            canonical_target is not None
            and (canonical_target.source_metadata or {}).get("timestamp_superseded") is True
        ):
            skip("corrected_key_already_superseded")
            continue

        # A shifted candle may occupy the canonical destination key of another
        # shifted candle. Preserve both by assigning the correction a versioned key.
        target_is_legacy = (
            canonical_target is not None and canonical_target.record_key in legacy_candidate_keys
        )
        corrected_key = (
            _repair_record_key(old, corrected_event) if target_is_legacy else canonical_key
        )
        target = (
            session.scalar(
                select(MarketRecord)
                .where(MarketRecord.record_key == corrected_key)
                .order_by(MarketRecord.revision_no.desc())
                .limit(1)
            )
            if target_is_legacy
            else canonical_target
        )
        if target is not None and (
            _utc(target.event_time_utc) != corrected_event or not _same_payload(old, target)
        ):
            skip("corrected_key_payload_conflict")
            continue

        candidates += 1
        candidates_by_kind[old.record_kind] = candidates_by_kind.get(old.record_kind, 0) + 1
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
                    "corrected_record_key": corrected_key,
                    "corrected_event_time_utc": corrected_event.isoformat(),
                    "timestamp_corrected_at_utc": now.isoformat(),
                    "original_event_time_utc": old_event.isoformat(),
                    "original_available_at_utc": _utc(old.available_at_utc).isoformat(),
                    "revision_reason": "legacy_timestamp_correction",
                }
            )
            if old.record_kind == "bar":
                broker_local_time = corrected_event.astimezone(zone).isoformat()
                corrected_metadata["broker_open_time"] = broker_local_time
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
        skipped_by_reason=skipped_by_reason,
        candidates_by_kind=candidates_by_kind,
    )
