"""Immutable snapshot hash tests."""
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.data.models import Base
from app.data.snapshots import SnapshotService

def test_snapshot_hash_detects_payload_mutation() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        service = SnapshotService(session)
        row = service.create(snapshot_key="snapshot-1",
            as_of_utc=datetime(2026, 1, 1, tzinfo=timezone.utc),
            query_spec={"instrument": "EURUSD", "fields": ["close"]})
        assert service.verify(row)
        row.query_spec = {"instrument": "XAUUSD"}
        assert not service.verify(row)
