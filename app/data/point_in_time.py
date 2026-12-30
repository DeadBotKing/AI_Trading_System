"""Read-only, as-of-scoped market and news retrieval."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.data.models import MarketRecord, NewsArticleRevision

MarketAvailabilityMode = Literal["observed", "bar_close_replay"]

_TIMEFRAME_LENGTHS = {
    "M1": timedelta(minutes=1),
    "M5": timedelta(minutes=5),
    "M15": timedelta(minutes=15),
    "M30": timedelta(minutes=30),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
    "W1": timedelta(days=7),
}


def active_market_record_key_filter() -> ColumnElement[bool]:
    """Exclude keys whose latest revision is a supersession marker.

    A later broker re-ingestion may legitimately reactivate a canonical key after
    a historical repair; older supersession markers must not hide that new revision.
    """
    latest_revision = (
        select(
            MarketRecord.record_key,
            func.max(MarketRecord.revision_no).label("revision_no"),
        )
        .group_by(MarketRecord.record_key)
        .subquery()
    )
    superseded_keys = (
        select(MarketRecord.record_key)
        .join(
            latest_revision,
            (MarketRecord.record_key == latest_revision.c.record_key)
            & (MarketRecord.revision_no == latest_revision.c.revision_no),
        )
        .where(MarketRecord.source_metadata["timestamp_superseded"].as_boolean().is_(True))
    )
    return MarketRecord.record_key.not_in(superseded_keys)


class InvalidAsOf(ValueError):
    """The requested simulation boundary is not a UTC-aware timestamp."""


def _validate_as_of(as_of_utc: datetime) -> None:
    if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
        raise InvalidAsOf("as_of_utc must be UTC-aware")


class PointInTimeDataService:
    """Expose observed records or explicitly simulated closed-bar history."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def market_records(
        self,
        *,
        as_of_utc: datetime,
        instrument: str,
        timeframe: str | None = None,
        availability_mode: MarketAvailabilityMode = "observed",
        replay_delay: timedelta = timedelta(seconds=2),
    ) -> list[MarketRecord]:
        """Return market records visible under the selected availability policy.

        Observed mode enforces the real ingestion timestamp, selects the latest
        revision known by the boundary, and exposes only explicitly finalized
        bars (ticks retain their ordinary observed-time behavior). Bar-close replay is a synthetic
        historical-replay policy for OHLC bars: visibility begins at nominal
        candle close plus replay_delay. Only revisions explicitly marked as
        closed by the ingestion adapter are eligible; the earliest eligible
        closed revision is selected, so pre-close partial snapshots are excluded
        while later corrections are not silently substituted into replay. This
        does not claim a downloaded snapshot reproduces the exact data a trader
        historically saw.
        """
        _validate_as_of(as_of_utc)
        if availability_mode not in ("observed", "bar_close_replay"):
            raise ValueError(f"unsupported market availability mode: {availability_mode!r}")

        filters = [
            active_market_record_key_filter(),
            MarketRecord.event_time_utc <= as_of_utc,
            MarketRecord.instrument == instrument,
        ]
        if timeframe is not None:
            filters.append(MarketRecord.timeframe == timeframe)

        if availability_mode == "observed":
            filters.extend(
                [
                    MarketRecord.available_at_utc <= as_of_utc,
                    or_(
                        MarketRecord.record_kind == "tick",
                        and_(
                            MarketRecord.record_kind == "bar",
                            MarketRecord.source_metadata["bar_status"].as_string() == "closed",
                        ),
                    ),
                ]
            )
            revision_number = func.max(MarketRecord.revision_no)
        else:
            if timeframe is None:
                raise ValueError("timeframe is required for bar_close_replay")
            if replay_delay < timedelta(0):
                raise ValueError("replay_delay must not be negative")
            interval = _TIMEFRAME_LENGTHS.get(timeframe)
            if interval is None:
                raise ValueError(f"unsupported replay timeframe: {timeframe!r}")
            filters.extend(
                [
                    MarketRecord.record_kind == "bar",
                    MarketRecord.source_metadata["bar_status"].as_string() == "closed",
                    MarketRecord.event_time_utc <= as_of_utc - interval - replay_delay,
                ]
            )
            revision_number = func.min(MarketRecord.revision_no)

        selected_revision = (
            select(
                MarketRecord.record_key,
                revision_number.label("revision_no"),
            )
            .where(*filters)
            .group_by(MarketRecord.record_key)
            .subquery()
        )
        stmt = (
            select(MarketRecord)
            .join(
                selected_revision,
                (MarketRecord.record_key == selected_revision.c.record_key)
                & (MarketRecord.revision_no == selected_revision.c.revision_no),
            )
            .where(MarketRecord.instrument == instrument)
        )
        if timeframe is not None:
            stmt = stmt.where(MarketRecord.timeframe == timeframe)
        if availability_mode == "bar_close_replay":
            stmt = stmt.where(MarketRecord.record_kind == "bar")
        return list(self._session.scalars(stmt.order_by(MarketRecord.event_time_utc)))

    def news_articles(
        self, *, as_of_utc: datetime, article_keys: list[str] | None = None
    ) -> list[NewsArticleRevision]:
        _validate_as_of(as_of_utc)
        latest_revision = (
            select(
                NewsArticleRevision.article_key,
                func.max(NewsArticleRevision.revision_no).label("revision_no"),
            )
            .where(
                NewsArticleRevision.published_at_utc <= as_of_utc,
                NewsArticleRevision.ingested_at_utc <= as_of_utc,
            )
            .group_by(NewsArticleRevision.article_key)
            .subquery()
        )
        stmt = (
            select(NewsArticleRevision)
            .join(
                latest_revision,
                (NewsArticleRevision.article_key == latest_revision.c.article_key)
                & (NewsArticleRevision.revision_no == latest_revision.c.revision_no),
            )
            .where(
                NewsArticleRevision.published_at_utc <= as_of_utc,
                NewsArticleRevision.ingested_at_utc <= as_of_utc,
            )
        )
        if article_keys is not None:
            stmt = stmt.where(NewsArticleRevision.article_key.in_(article_keys))
        return list(self._session.scalars(stmt.order_by(NewsArticleRevision.published_at_utc)))

    def add_market_record(self, record: MarketRecord) -> None:
        raise PermissionError("PointInTimeDataService is read-only; use ingestion repositories")
