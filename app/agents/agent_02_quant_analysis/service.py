"""Point-in-time orchestration for deterministic quantitative features."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.agents.agent_02_quant_analysis.indicators import (
    PriceBar,
    QuantFeatureSet,
    calculate_features,
)
from app.data.point_in_time import MarketAvailabilityMode, PointInTimeDataService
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


def _database_timestamp_to_utc(value: datetime) -> datetime:
    """Normalize SQLite's timezone-naive round-trip of UTC columns."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class QuantAnalysisService:
    """Build features from observed or explicitly simulated PIT-visible bars."""

    def __init__(self, session: Session) -> None:
        self._point_in_time = PointInTimeDataService(session)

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
        """Load PIT-visible closed bars and calculate deterministic features.

        Observed mode requires actual ingestion by the as-of boundary.
        Bar-close replay instead applies the explicit synthetic close-plus-delay
        policy in PointInTimeDataService; it is not evidence of historical
        publication or broker availability.
        """
        interval = _TIMEFRAME_LENGTHS[timeframe]
        records = self._point_in_time.market_records(
            as_of_utc=as_of_utc,
            instrument=instrument,
            timeframe=timeframe.value,
            availability_mode=availability_mode,
            replay_delay=replay_delay,
        )
        bars: list[PriceBar] = []
        for record in records:
            if record.record_kind != "bar":
                continue
            open_time = _database_timestamp_to_utc(record.event_time_utc)
            if open_time + interval > as_of_utc:
                continue
            open_price = record.open
            high = record.high
            low = record.low
            close = record.close
            if open_price is None or high is None or low is None or close is None:
                raise ValueError(f"bar {record.record_key!r} has incomplete OHLC values")
            bars.append(
                PriceBar(
                    open_time_utc=open_time,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                )
            )
        return calculate_features(
            instrument=instrument,
            timeframe=timeframe,
            bars=bars,
            as_of_utc=as_of_utc,
            support_resistance_window=support_resistance_window,
        )
