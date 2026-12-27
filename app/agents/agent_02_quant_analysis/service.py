"""Point-in-time quantitative analysis with immutable feature persistence."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.agent_02_quant_analysis.indicators import (
    FEATURE_VERSION,
    PriceBar,
    QuantFeatureSet,
    calculate_features,
)
from app.data.models import FeatureSet, MarketRecord
from app.data.point_in_time import MarketAvailabilityMode, PointInTimeDataService
from app.data.snapshots import (
    SnapshotService,
    canonical_sha256,
    market_record_snapshot_member,
)
from app.domain.enums import Timeframe

_TIMEFRAME_LENGTHS = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(days=7),
}


@dataclass(frozen=True, slots=True)
class PersistedQuantAnalysis:
    """Feature output plus the immutable source and output row identifiers."""

    features: QuantFeatureSet
    snapshot_id: int
    feature_set_id: int


def _database_timestamp_to_utc(value: datetime) -> datetime:
    """Normalize SQLite's timezone-naive round-trip of UTC columns."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _legacy_record_manifest(record: MarketRecord) -> dict[str, Any]:
    """Recreate the pre-market-member-v1 Agent 02 snapshot manifest for old runs."""
    content = {
        "record_key": record.record_key,
        "revision_no": record.revision_no,
        "record_kind": record.record_kind,
        "instrument": record.instrument,
        "timeframe": record.timeframe,
        "event_time_utc": _database_timestamp_to_utc(record.event_time_utc).isoformat(),
        "available_at_utc": _database_timestamp_to_utc(record.available_at_utc).isoformat(),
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
        "record_id": f"{record.record_key}:{record.revision_no}",
        "content_hash": canonical_sha256(content),
    }


def _json_feature_values(features: QuantFeatureSet) -> dict[str, Any]:
    values = {
        key: str(value) if isinstance(value, Decimal) else value
        for key, value in features.values.items()
    }
    return {
        "as_of_utc": features.as_of_utc.isoformat(),
        "sample_size": features.sample_size,
        "warnings": list(features.warnings),
        "values": values,
    }


class QuantAnalysisService:
    """Build features from PIT-visible bars and optionally persist reproducible outputs."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._point_in_time = PointInTimeDataService(session)

    def _load_closed_bars(
        self,
        *,
        instrument: str,
        timeframe: Timeframe,
        as_of_utc: datetime,
        availability_mode: MarketAvailabilityMode,
        replay_delay: timedelta,
    ) -> tuple[list[MarketRecord], list[PriceBar]]:
        if not instrument.strip():
            raise ValueError("instrument must not be empty")
        interval = _TIMEFRAME_LENGTHS[timeframe]
        records = self._point_in_time.market_records(
            as_of_utc=as_of_utc,
            instrument=instrument,
            timeframe=timeframe.value,
            availability_mode=availability_mode,
            replay_delay=replay_delay,
        )
        closed_records: list[MarketRecord] = []
        bars: list[PriceBar] = []
        for record in records:
            if record.record_kind != "bar":
                continue
            open_time = _database_timestamp_to_utc(record.event_time_utc)
            if open_time + interval > as_of_utc:
                continue
            if record.quality_flags:
                flags = ", ".join(str(flag) for flag in record.quality_flags)
                raise ValueError(
                    f"bar {record.record_key!r} has quality flags and is not eligible: {flags}"
                )
            open_price = record.open
            high = record.high
            low = record.low
            close = record.close
            if open_price is None or high is None or low is None or close is None:
                raise ValueError(f"bar {record.record_key!r} has incomplete OHLC values")
            closed_records.append(record)
            bars.append(
                PriceBar(
                    open_time_utc=open_time,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                )
            )
        return closed_records, bars

    def load_closed_bars(
        self,
        *,
        instrument: str,
        timeframe: Timeframe,
        as_of_utc: datetime,
        availability_mode: MarketAvailabilityMode = "observed",
        replay_delay: timedelta = timedelta(seconds=2),
    ) -> tuple[PriceBar, ...]:
        """Return the exact closed, point-in-time bars used by Agent 2."""
        _, bars = self._load_closed_bars(
            instrument=instrument,
            timeframe=timeframe,
            as_of_utc=as_of_utc,
            availability_mode=availability_mode,
            replay_delay=replay_delay,
        )
        return tuple(bars)

    def analyze(
        self,
        *,
        instrument: str,
        timeframe: Timeframe,
        as_of_utc: datetime,
        support_resistance_window: int = 20,
        availability_mode: MarketAvailabilityMode = "observed",
        replay_delay: timedelta = timedelta(seconds=2),
    ) -> QuantFeatureSet:
        """Calculate features without persisting them."""
        _, bars = self._load_closed_bars(
            instrument=instrument,
            timeframe=timeframe,
            as_of_utc=as_of_utc,
            availability_mode=availability_mode,
            replay_delay=replay_delay,
        )
        return calculate_features(
            instrument=instrument,
            timeframe=timeframe,
            bars=bars,
            as_of_utc=as_of_utc,
            support_resistance_window=support_resistance_window,
        )

    def analyze_and_persist(
        self,
        *,
        instrument: str,
        timeframe: Timeframe,
        as_of_utc: datetime,
        support_resistance_window: int = 20,
        availability_mode: MarketAvailabilityMode = "observed",
        replay_delay: timedelta = timedelta(seconds=2),
        snapshot_manifest_version: str | None = "market-member-v1",
    ) -> PersistedQuantAnalysis:
        """Persist a feature set linked to a hash-verified immutable market snapshot.

        The caller owns the transaction and must commit or roll it back. Repeated
        identical requests reuse both records. A changed source manifest for an
        existing snapshot identity fails closed rather than overwriting history.
        """
        records, bars = self._load_closed_bars(
            instrument=instrument,
            timeframe=timeframe,
            as_of_utc=as_of_utc,
            availability_mode=availability_mode,
            replay_delay=replay_delay,
        )
        features = calculate_features(
            instrument=instrument,
            timeframe=timeframe,
            bars=bars,
            as_of_utc=as_of_utc,
            support_resistance_window=support_resistance_window,
        )
        if snapshot_manifest_version not in (None, "market-member-v1"):
            raise ValueError("unsupported Agent 02 snapshot manifest version")
        query_spec: dict[str, Any] = {
            "agent": "agent_02_quant_analysis",
            "instrument": instrument,
            "timeframe": timeframe.value,
            "availability_mode": availability_mode,
            "replay_delay_seconds": (
                replay_delay.total_seconds()
                if snapshot_manifest_version is None
                or availability_mode == "bar_close_replay"
                else 0.0
            ),
            "support_resistance_window": support_resistance_window,
            "feature_version": FEATURE_VERSION,
        }
        if snapshot_manifest_version is not None:
            query_spec["manifest_version"] = snapshot_manifest_version
        snapshot_identity = canonical_sha256(
            {"as_of_utc": as_of_utc.isoformat(), "query_spec": query_spec}
        )
        snapshot = SnapshotService(self._session).get_or_create(
            snapshot_key=f"quant:{snapshot_identity}",
            as_of_utc=as_of_utc,
            query_spec=query_spec,
            members=[
                (
                    _legacy_record_manifest(record)
                    if snapshot_manifest_version is None
                    else market_record_snapshot_member(record)
                )
                for record in records
            ],
        )
        feature_values = _json_feature_values(features)
        existing = self._session.scalar(
            select(FeatureSet).where(
                FeatureSet.source_snapshot_id == snapshot.id,
                FeatureSet.instrument == instrument,
                FeatureSet.timeframe == timeframe.value,
                FeatureSet.feature_version == features.feature_version,
            )
        )
        if existing is not None:
            if existing.feature_values != feature_values:
                raise ValueError("persisted feature identity produced different calculated values")
            return PersistedQuantAnalysis(
                features=features,
                snapshot_id=snapshot.id,
                feature_set_id=existing.id,
            )

        row = FeatureSet(
            instrument=instrument,
            timeframe=timeframe.value,
            as_of_utc=as_of_utc,
            feature_version=features.feature_version,
            source_snapshot_id=snapshot.id,
            feature_values=feature_values,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            concurrent = self._session.scalar(
                select(FeatureSet).where(
                    FeatureSet.source_snapshot_id == snapshot.id,
                    FeatureSet.instrument == instrument,
                    FeatureSet.timeframe == timeframe.value,
                    FeatureSet.feature_version == features.feature_version,
                )
            )
            if concurrent is None or concurrent.feature_values != feature_values:
                raise ValueError(
                    "concurrent feature persistence produced a conflicting result"
                ) from exc
            row = concurrent
        return PersistedQuantAnalysis(
            features=features,
            snapshot_id=snapshot.id,
            feature_set_id=row.id,
        )
