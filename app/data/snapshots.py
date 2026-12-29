"""Immutable dataset snapshot creation, idempotency, and verification."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models import DatasetSnapshot, MarketRecord


def _utc_iso(value: datetime) -> str:
    """Return a canonical UTC timestamp, including SQLite's naive UTC round-trip."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    else:
        value = value.astimezone(UTC)
    return value.isoformat()


def canonical_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _snapshot_payload(
    *,
    snapshot_key: str,
    as_of_utc: datetime,
    query_spec: dict[str, Any],
    members: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
        raise ValueError("as_of_utc must be UTC-aware")
    if not snapshot_key.strip():
        raise ValueError("snapshot_key must not be empty")
    manifest = sorted(
        members or [],
        key=lambda item: (str(item.get("domain", "")), str(item.get("record_id", ""))),
    )
    return {
        "snapshot_key": snapshot_key,
        "as_of_utc": _utc_iso(as_of_utc),
        "query_spec": query_spec,
        "member_manifest": manifest,
    }


class SnapshotService:
    """Create immutable snapshots and safely reuse only byte-equivalent identities."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        snapshot_key: str,
        as_of_utc: datetime,
        query_spec: dict[str, Any],
        members: list[dict[str, Any]] | None = None,
    ) -> DatasetSnapshot:
        payload = _snapshot_payload(
            snapshot_key=snapshot_key,
            as_of_utc=as_of_utc,
            query_spec=query_spec,
            members=members,
        )
        row = DatasetSnapshot(
            snapshot_key=snapshot_key,
            snapshot_sha256=canonical_sha256(payload),
            as_of_utc=as_of_utc.astimezone(UTC),
            created_at_utc=datetime.now(UTC),
            query_spec=query_spec,
            member_manifest=payload["member_manifest"],
        )
        self._session.add(row)
        self._session.flush()
        return row

    def get_or_create(
        self,
        *,
        snapshot_key: str,
        as_of_utc: datetime,
        query_spec: dict[str, Any],
        members: list[dict[str, Any]] | None = None,
    ) -> DatasetSnapshot:
        """Reuse a snapshot only when its complete immutable content hash matches."""
        payload = _snapshot_payload(
            snapshot_key=snapshot_key,
            as_of_utc=as_of_utc,
            query_spec=query_spec,
            members=members,
        )
        expected_hash = canonical_sha256(payload)
        existing = self._session.scalar(
            select(DatasetSnapshot).where(DatasetSnapshot.snapshot_key == snapshot_key)
        )
        if existing is not None:
            if not self.verify(existing):
                raise ValueError("stored dataset snapshot failed hash verification")
            if existing.snapshot_sha256 != expected_hash:
                raise ValueError("snapshot key already exists with different source data")
            return existing

        row = DatasetSnapshot(
            snapshot_key=snapshot_key,
            snapshot_sha256=expected_hash,
            as_of_utc=as_of_utc.astimezone(UTC),
            created_at_utc=datetime.now(UTC),
            query_spec=query_spec,
            member_manifest=payload["member_manifest"],
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError:
            concurrent = self._session.scalar(
                select(DatasetSnapshot).where(DatasetSnapshot.snapshot_key == snapshot_key)
            )
            if (
                concurrent is None
                or not self.verify(concurrent)
                or concurrent.snapshot_sha256 != expected_hash
            ):
                raise ValueError(
                    "concurrent snapshot creation produced a conflicting identity"
                ) from None
            return concurrent
        return row

    @staticmethod
    def verify(row: DatasetSnapshot) -> bool:
        payload = {
            "snapshot_key": row.snapshot_key,
            "as_of_utc": _utc_iso(row.as_of_utc),
            "query_spec": row.query_spec,
            "member_manifest": row.member_manifest,
        }
        return canonical_sha256(payload) == row.snapshot_sha256


def market_record_snapshot_member(record: MarketRecord) -> dict[str, Any]:
    """Return a stable source-manifest entry for one immutable market revision."""
    if record.record_kind != "bar":
        raise ValueError("only market bar records can enter a walk-forward snapshot")
    payload = {
        "record_key": record.record_key,
        "revision_no": record.revision_no,
        "record_kind": record.record_kind,
        "instrument": record.instrument,
        "timeframe": record.timeframe,
        "event_time_utc": _utc_iso(record.event_time_utc),
        "available_at_utc": _utc_iso(record.available_at_utc),
        "open": str(record.open) if record.open is not None else None,
        "high": str(record.high) if record.high is not None else None,
        "low": str(record.low) if record.low is not None else None,
        "close": str(record.close) if record.close is not None else None,
        "volume": str(record.volume) if record.volume is not None else None,
        "tick_volume": record.tick_volume,
        "spread_points": record.spread_points,
        "source": record.source,
        "quality_flags": record.quality_flags,
        "source_metadata": record.source_metadata,
    }
    return {
        "domain": "market",
        "record_id": f"{record.record_key}#r{record.revision_no}",
        "content_hash": canonical_sha256(payload),
    }
