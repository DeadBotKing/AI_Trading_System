"""Immutable, snapshot-bound persistence for Agent 5 forecast outputs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.data.models import DatasetSnapshot, FeatureSet, Forecast
from app.data.snapshots import SnapshotService
from app.domain.enums import Timeframe
from app.domain.hashing import canonical_payload_sha256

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
_FORECAST_KINDS = frozenset({"technical", "scenario", "statistical"})


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class PersistedForecast:
    record_id: int
    forecast_sha256: str
    reused_existing: bool


class ForecastRepository:
    """Append-only, idempotent forecast persistence with verified Agent 2 provenance.

    The caller owns the SQLAlchemy transaction. Forecast rows are never updated
    in place; a changed output creates a different content-addressed record.
    """

    def persist(
        self,
        session: Session,
        *,
        instrument: str,
        timeframe: Timeframe,
        forecast_kind: str,
        as_of_utc: datetime,
        target_time_utc: datetime,
        horizon_bars: int,
        model_version: str,
        feature_version: str,
        source_snapshot_id: int,
        source_feature_set_id: int,
        forecast_values: dict[str, Any],
    ) -> PersistedForecast:
        if not instrument.strip():
            raise ValueError("instrument must not be empty")
        if forecast_kind not in _FORECAST_KINDS:
            raise ValueError("forecast_kind must be technical, scenario or statistical")
        if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
            raise ValueError("as_of_utc must be timezone-aware UTC")
        if target_time_utc.tzinfo is None or (
            target_time_utc.utcoffset() != UTC.utcoffset(target_time_utc)
        ):
            raise ValueError("target_time_utc must be timezone-aware UTC")
        if not 1 <= horizon_bars <= 1000:
            raise ValueError("horizon_bars must be between 1 and 1000")
        if not model_version.strip() or not feature_version.strip():
            raise ValueError("model_version and feature_version must not be empty")
        if source_snapshot_id <= 0 or source_feature_set_id <= 0:
            raise ValueError("source snapshot and feature-set identifiers must be positive")
        expected_target = as_of_utc + _TIMEFRAME_INTERVALS[timeframe] * horizon_bars
        if target_time_utc != expected_target:
            raise ValueError("target_time_utc does not match timeframe and horizon_bars")
        if not isinstance(forecast_values, dict):
            raise ValueError("forecast_values must be a JSON object")

        try:
            json.dumps(forecast_values, sort_keys=True, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("forecast_values must contain finite JSON-compatible data") from exc

        snapshot = session.get(DatasetSnapshot, source_snapshot_id)
        feature_set = session.get(FeatureSet, source_feature_set_id)
        if snapshot is None or not isinstance(snapshot.query_spec, dict):
            raise ValueError("forecast source snapshot is missing or invalid")
        if not SnapshotService.verify(snapshot):
            raise ValueError("forecast source snapshot failed hash verification")
        if feature_set is None:
            raise ValueError("forecast source feature set does not exist")
        if (
            feature_set.source_snapshot_id != snapshot.id
            or feature_set.instrument != instrument
            or feature_set.timeframe != timeframe.value
            or feature_set.feature_version != feature_version
            or _utc(feature_set.as_of_utc) != _utc(as_of_utc)
        ):
            raise ValueError("forecast source feature set does not match the supplied provenance")
        if (
            snapshot.query_spec.get("instrument") != instrument
            or snapshot.query_spec.get("timeframe") != timeframe.value
            or snapshot.query_spec.get("feature_version") != feature_version
            or _utc(snapshot.as_of_utc) != _utc(as_of_utc)
        ):
            raise ValueError("forecast source snapshot does not match the supplied provenance")
        if feature_set.feature_values.get("as_of_utc") != _utc(as_of_utc).isoformat():
            raise ValueError("forecast feature values have a mismatched as-of timestamp")

        stored_values = {
            "schema_version": "forecast-record-v1",
            "feature_version": feature_version,
            "source_snapshot_id": snapshot.id,
            "source_feature_set_id": feature_set.id,
            "values": forecast_values,
        }
        identity = {
            "instrument": instrument,
            "timeframe": timeframe.value,
            "forecast_kind": forecast_kind,
            "as_of_utc": _utc(as_of_utc).isoformat(),
            "target_time_utc": _utc(target_time_utc).isoformat(),
            "horizon_bars": horizon_bars,
            "model_version": model_version.strip(),
            "source_snapshot_id": snapshot.id,
            "source_feature_set_id": feature_set.id,
            "forecast_values": stored_values,
        }
        digest = canonical_payload_sha256(identity)

        def find_existing() -> Forecast | None:
            return session.scalar(
                select(Forecast).where(Forecast.forecast_sha256 == digest)
            )

        def verify_existing(row: Forecast) -> None:
            if (
                row.instrument != instrument
                or row.horizon != f"{timeframe.value}:{horizon_bars}b"
                or row.timeframe != timeframe.value
                or row.forecast_kind != forecast_kind
                or row.horizon_bars != horizon_bars
                or row.model_version != model_version.strip()
                or row.source_snapshot_id != snapshot.id
                or row.source_feature_set_id != feature_set.id
                or _utc(row.issued_at_utc) != _utc(as_of_utc)
                or _utc(row.target_time_utc) != _utc(target_time_utc)
                or row.forecast_values != stored_values
            ):
                raise ValueError("stored forecast hash resolves to a different payload")

        existing = find_existing()
        if existing is not None:
            verify_existing(existing)
            return PersistedForecast(existing.id, digest, True)

        row = Forecast(
            instrument=instrument,
            horizon=f"{timeframe.value}:{horizon_bars}b",
            issued_at_utc=_utc(as_of_utc),
            target_time_utc=_utc(target_time_utc),
            model_version=model_version.strip(),
            forecast_values=stored_values,
            source_snapshot_id=snapshot.id,
            source_feature_set_id=feature_set.id,
            timeframe=timeframe.value,
            forecast_kind=forecast_kind,
            horizon_bars=horizon_bars,
            forecast_sha256=digest,
        )
        try:
            with session.begin_nested():
                session.add(row)
                session.flush()
        except IntegrityError:
            concurrent = find_existing()
            if concurrent is None:
                raise
            verify_existing(concurrent)
            return PersistedForecast(concurrent.id, digest, True)
        return PersistedForecast(row.id, digest, False)
