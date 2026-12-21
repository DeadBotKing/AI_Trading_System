"""Immutable dataset snapshot creation and verification."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.data.models import DatasetSnapshot


def canonical_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class SnapshotService:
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
        if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
            raise ValueError("as_of_utc must be UTC-aware")
        manifest = sorted(
            members or [],
            key=lambda item: (str(item.get("domain", "")), str(item.get("record_id", ""))),
        )
        payload = {
            "snapshot_key": snapshot_key,
            "as_of_utc": as_of_utc.isoformat(),
            "query_spec": query_spec,
            "member_manifest": manifest,
        }
        row = DatasetSnapshot(
            snapshot_key=snapshot_key,
            snapshot_sha256=canonical_sha256(payload),
            as_of_utc=as_of_utc,
            created_at_utc=datetime.now(UTC),
            query_spec=query_spec,
            member_manifest=manifest,
        )
        self._session.add(row)
        self._session.flush()
        return row

    @staticmethod
    def verify(row: DatasetSnapshot) -> bool:
        payload = {
            "snapshot_key": row.snapshot_key,
            "as_of_utc": row.as_of_utc.isoformat(),
            "query_spec": row.query_spec,
            "member_manifest": row.member_manifest,
        }
        return canonical_sha256(payload) == row.snapshot_sha256
