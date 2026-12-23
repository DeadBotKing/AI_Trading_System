"""Immutable snapshot hash tests."""

from datetime import UTC, datetime

from app.data.models import Base
from app.data.snapshots import SnapshotService
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def test_snapshot_hash_detects_query_or_member_mutation() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        service = SnapshotService(session)
        row = service.create(
            snapshot_key="snapshot-1",
            as_of_utc=datetime(2026, 1, 1, tzinfo=UTC),
            query_spec={"instrument": "EURUSD", "fields": ["close"]},
            members=[{"domain": "market", "record_id": "42", "content_hash": "a" * 64}],
        )
        assert service.verify(row)
        row.member_manifest[0]["record_id"] = "43"
        assert not service.verify(row)
