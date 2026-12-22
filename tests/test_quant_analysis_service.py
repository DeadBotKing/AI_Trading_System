"""Integration tests for point-in-time quantitative analysis."""

from datetime import UTC, datetime, timedelta

from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.data.models import Base, DatasetSnapshot, FeatureSet, MarketRecord
from app.data.snapshots import SnapshotService
from app.domain.enums import Timeframe
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def test_quant_service_uses_only_closed_point_in_time_bars() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="fixture",
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()

        result = QuantAnalysisService(session).analyze(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )

    assert result.sample_size == 2
    assert result.as_of_utc == as_of
    assert result.instrument == "EURUSD"
    assert result.timeframe is Timeframe.M5


def test_quant_service_rejects_naive_as_of_boundary() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        try:
            QuantAnalysisService(session).analyze(
                instrument="EURUSD",
                timeframe=Timeframe.M5,
                as_of_utc=datetime(2026, 12, 21, 10, 12),
            )
        except ValueError as exc:
            assert "UTC-aware" in str(exc)
        else:
            raise AssertionError("naive as-of timestamp must fail closed")


def test_quant_service_supports_explicit_bar_close_replay() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"replay-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of + timedelta(days=1),
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="MetaTrader5",
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()

        result = QuantAnalysisService(session).analyze(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
            availability_mode="bar_close_replay",
            replay_delay=timedelta(seconds=2),
        )

    assert result.sample_size == 2
    assert result.as_of_utc == as_of


def test_quant_service_persists_idempotent_features_with_verified_source_snapshot() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"persist-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="fixture",
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()
        service = QuantAnalysisService(session)
        first = service.analyze_and_persist(
            instrument="EURUSD", timeframe=Timeframe.M5, as_of_utc=as_of
        )
        second = service.analyze_and_persist(
            instrument="EURUSD", timeframe=Timeframe.M5, as_of_utc=as_of
        )
        session.commit()
        assert first.snapshot_id == second.snapshot_id
        assert first.feature_set_id == second.feature_set_id
        assert first.features.sample_size == 2
        snapshot = session.get(DatasetSnapshot, first.snapshot_id)
        feature_set = session.get(FeatureSet, first.feature_set_id)
        assert snapshot is not None and SnapshotService.verify(snapshot)
        assert feature_set is not None
        assert feature_set.source_snapshot_id == snapshot.id
        assert feature_set.feature_values["sample_size"] == 2
        assert len(snapshot.member_manifest) == 2
        assert session.query(DatasetSnapshot).count() == 1
        assert session.query(FeatureSet).count() == 1
    engine.dispose()
