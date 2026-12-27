"""Immutable snapshot hash tests."""

from datetime import UTC, datetime

from app.data.models import Base, DatasetSnapshot
from app.data.snapshots import SnapshotService
from sqlalchemy import create_engine, select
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
        session.commit()
        session.expire_all()
        reloaded = session.scalar(
            select(DatasetSnapshot).where(DatasetSnapshot.snapshot_key == "snapshot-1")
        )
        assert reloaded is not None and service.verify(reloaded)
        row = reloaded
        row.member_manifest[0]["record_id"] = "43"
        assert not service.verify(row)


def test_snapshot_get_or_create_rejects_changed_members_for_same_identity() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        service = SnapshotService(session)
        arguments = {
            "snapshot_key": "immutable-snapshot",
            "as_of_utc": datetime(2026, 1, 1, tzinfo=UTC),
            "query_spec": {"instrument": "EURUSD"},
            "members": [{"domain": "market", "record_id": "bar-1", "content_hash": "a" * 64}],
        }
        first = service.get_or_create(**arguments)
        repeated = service.get_or_create(**arguments)
        assert first.id == repeated.id
        changed = {
            **arguments,
            "members": [{"domain": "market", "record_id": "bar-1", "content_hash": "b" * 64}],
        }
        try:
            service.get_or_create(**changed)
        except ValueError as exc:
            assert "different source data" in str(exc)
        else:
            raise AssertionError("changed source data must not reuse an immutable snapshot")
    engine.dispose()
