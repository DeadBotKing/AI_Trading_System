"""Read-only, as-of-scoped market and news retrieval."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models import MarketRecord, NewsArticleRevision


class InvalidAsOf(ValueError):
    """The requested simulation boundary is not a UTC-aware timestamp."""


def _validate_as_of(as_of_utc: datetime) -> None:
    if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
        raise InvalidAsOf("as_of_utc must be UTC-aware")


class PointInTimeDataService:
    """Expose only records both occurring and becoming available by as_of_utc."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def market_records(
        self, *, as_of_utc: datetime, instrument: str, timeframe: str | None = None
    ) -> list[MarketRecord]:
        _validate_as_of(as_of_utc)
        filters = [
            MarketRecord.event_time_utc <= as_of_utc,
            MarketRecord.available_at_utc <= as_of_utc,
            MarketRecord.instrument == instrument,
        ]
        if timeframe is not None:
            filters.append(MarketRecord.timeframe == timeframe)
        latest_revision = (
            select(MarketRecord.record_key, func.max(MarketRecord.revision_no).label("revision_no"))
            .where(*filters)
            .group_by(MarketRecord.record_key)
            .subquery()
        )
        stmt = (
            select(MarketRecord)
            .join(
                latest_revision,
                (MarketRecord.record_key == latest_revision.c.record_key)
                & (MarketRecord.revision_no == latest_revision.c.revision_no),
            )
            .where(MarketRecord.instrument == instrument)
        )
        if timeframe is not None:
            stmt = stmt.where(MarketRecord.timeframe == timeframe)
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
