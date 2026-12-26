from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.agents.agent_05_forecasting.repository import ForecastRepository, PersistedForecast
from app.data.models import Base, DatasetSnapshot, FeatureSet, Forecast
from app.data.snapshots import SnapshotService
from app.domain.enums import Timeframe
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


NOW = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)


def _source(session: Session) -> tuple[DatasetSnapshot, FeatureSet]:
    snapshot = SnapshotService(session).get_or_create(
        snapshot_key="forecast-repository-fixture",
        as_of_utc=NOW,
        query_spec={
            "agent": "agent_02_quant_analysis",
            "instrument": "EURUSD",
            "timeframe": "M5",
            "feature_version": "quant-v5",
        },
        members=[],
    )
    feature_set = FeatureSet(
        instrument="EURUSD",
        timeframe="M5",
        as_of_utc=NOW,
        feature_version="quant-v5",
        source_snapshot_id=snapshot.id,
        feature_values={"as_of_utc": NOW.isoformat(), "sample_size": 100, "values": {}},
    )
    session.add(feature_set)
    session.flush()
    return snapshot, feature_set


def _persist(
    session: Session, snapshot: DatasetSnapshot, feature_set: FeatureSet
) -> PersistedForecast:
    return ForecastRepository().persist(
        session,
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        forecast_kind="scenario",
        as_of_utc=NOW,
        target_time_utc=NOW + timedelta(hours=1),
        horizon_bars=12,
        model_version="local-scenario-test-v1",
        feature_version="quant-v5",
        source_snapshot_id=snapshot.id,
        source_feature_set_id=feature_set.id,
        forecast_values={"bullish_probability": "0.8", "bearish_probability": "0.1"},
    )


def test_forecast_repository_is_idempotent_and_snapshot_bound() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot, feature_set = _source(session)
        first = _persist(session, snapshot, feature_set)
        second = _persist(session, snapshot, feature_set)
        session.commit()

        rows = session.scalars(select(Forecast)).all()
        assert first.record_id == second.record_id
        assert first.forecast_sha256 == second.forecast_sha256
        assert first.reused_existing is False
        assert second.reused_existing is True
        assert len(rows) == 1
        assert rows[0].source_snapshot_id == snapshot.id
        assert rows[0].source_feature_set_id == feature_set.id
        assert rows[0].timeframe == "M5"
        assert rows[0].forecast_kind == "scenario"
        assert rows[0].horizon_bars == 12
    engine.dispose()


def test_forecast_repository_rejects_tampered_snapshot() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot, feature_set = _source(session)
        snapshot.member_manifest = [{"domain": "market", "record_id": "tampered"}]
        session.commit()

        with pytest.raises(ValueError, match="snapshot.*hash verification"):
            _persist(session, snapshot, feature_set)
    engine.dispose()


def test_forecast_repository_rejects_mismatched_feature_set() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot, feature_set = _source(session)
        feature_set.timeframe = "H1"
        session.commit()

        with pytest.raises(ValueError, match="feature set"):
            _persist(session, snapshot, feature_set)
    engine.dispose()


def test_forecast_repository_detects_payload_mutation_under_existing_hash() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot, feature_set = _source(session)
        persisted = _persist(session, snapshot, feature_set)
        session.commit()
        row = session.get(Forecast, persisted.record_id)
        assert row is not None
        row.forecast_values = {"tampered": True}
        session.commit()

        with pytest.raises(ValueError, match="different payload"):
            _persist(session, snapshot, feature_set)
    engine.dispose()
