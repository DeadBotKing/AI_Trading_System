"""Leakage tests for market and news as-of visibility."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from decimal import Decimal

from app.data.models import Base, MarketRecord, NewsArticleRevision, NewsSource
from app.data.point_in_time import InvalidAsOf, PointInTimeDataService
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def dt(minutes: int) -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=minutes)


def make_session() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_market_data_respects_event_and_availability_time() -> None:
    with make_session() as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="bar-1",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(1),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.1",
                    source="fixture",
                    source_metadata={"bar_status": "closed"},
                ),
                MarketRecord(
                    record_key="bar-2",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(2),
                    available_at_utc=dt(5),
                    open="1.1",
                    high="1.3",
                    low="1.0",
                    close="1.2",
                    source="fixture",
                    source_metadata={"bar_status": "closed"},
                ),
            ]
        )
        session.commit()
        visible = PointInTimeDataService(session).market_records(
            as_of_utc=dt(3), instrument="EURUSD"
        )
        assert [row.record_key for row in visible] == ["bar-1"]


def test_market_correction_does_not_rewrite_prior_view() -> None:
    with make_session() as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="tick-1",
                    revision_no=1,
                    record_kind="tick",
                    instrument="XAUUSD",
                    event_time_utc=dt(0),
                    available_at_utc=dt(1),
                    bid="2000",
                    ask="2001",
                    source="fixture",
                ),
                MarketRecord(
                    record_key="tick-1",
                    revision_no=2,
                    record_kind="tick",
                    instrument="XAUUSD",
                    event_time_utc=dt(0),
                    available_at_utc=dt(5),
                    bid="2000",
                    ask="2002",
                    source="corrected",
                ),
            ]
        )
        session.commit()
        service = PointInTimeDataService(session)
        old = service.market_records(as_of_utc=dt(3), instrument="XAUUSD")
        new = service.market_records(as_of_utc=dt(6), instrument="XAUUSD")
        assert old[0].revision_no == 1
        assert new[0].revision_no == 2


def test_news_requires_publication_and_ingestion_before_as_of() -> None:
    with make_session() as session:
        source = NewsSource(source_key="fixture", provider="test")
        session.add(source)
        session.flush()
        session.add_all(
            [
                NewsArticleRevision(
                    article_key="early",
                    revision_no=1,
                    source_id=source.id,
                    published_at_utc=dt(0),
                    ingested_at_utc=dt(1),
                    content_hash="a" * 64,
                ),
                NewsArticleRevision(
                    article_key="late-ingest",
                    revision_no=1,
                    source_id=source.id,
                    published_at_utc=dt(0),
                    ingested_at_utc=dt(5),
                    content_hash="b" * 64,
                ),
                NewsArticleRevision(
                    article_key="future-pub",
                    revision_no=1,
                    source_id=source.id,
                    published_at_utc=dt(5),
                    ingested_at_utc=dt(6),
                    content_hash="c" * 64,
                ),
            ]
        )
        session.commit()
        rows = PointInTimeDataService(session).news_articles(as_of_utc=dt(3))
        assert [row.article_key for row in rows] == ["early"]


def test_news_correction_is_visible_only_after_ingestion() -> None:
    with make_session() as session:
        source = NewsSource(source_key="fixture", provider="test")
        session.add(source)
        session.flush()
        session.add_all(
            [
                NewsArticleRevision(
                    article_key="story",
                    revision_no=1,
                    source_id=source.id,
                    published_at_utc=dt(0),
                    ingested_at_utc=dt(1),
                    content_hash="a" * 64,
                ),
                NewsArticleRevision(
                    article_key="story",
                    revision_no=2,
                    source_id=source.id,
                    published_at_utc=dt(0),
                    ingested_at_utc=dt(5),
                    corrected_at_utc=dt(5),
                    content_hash="d" * 64,
                ),
            ]
        )
        session.commit()
        service = PointInTimeDataService(session)
        assert service.news_articles(as_of_utc=dt(3))[0].revision_no == 1
        assert service.news_articles(as_of_utc=dt(6))[0].revision_no == 2


def test_naive_as_of_is_rejected() -> None:
    with make_session() as session:
        try:
            PointInTimeDataService(session).market_records(
                as_of_utc=datetime(2026, 1, 1), instrument="EURUSD"
            )
        except InvalidAsOf:
            pass
        else:
            raise AssertionError("naive as_of must fail closed")



def test_bar_close_replay_uses_synthetic_close_time_and_first_revision() -> None:
    with make_session() as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="replay-bar",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(20),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.1",
                    source="MetaTrader5",
                    source_metadata={"bar_status": "closed"},
                ),
                MarketRecord(
                    record_key="replay-bar",
                    revision_no=2,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(30),
                    open="1.0",
                    high="1.3",
                    low="0.9",
                    close="1.2",
                    source="later-correction",
                    source_metadata={"bar_status": "closed"},
                ),
            ]
        )
        session.commit()
        service = PointInTimeDataService(session)

        before_available = service.market_records(
            as_of_utc=dt(5) + timedelta(seconds=1),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="bar_close_replay",
        )
        after_replay_close = service.market_records(
            as_of_utc=dt(5) + timedelta(seconds=2),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="bar_close_replay",
        )

        assert before_available == []
        assert len(after_replay_close) == 1
        assert after_replay_close[0].revision_no == 1
        stored_available_at = after_replay_close[0].available_at_utc
        # SQLite drops timezone metadata for DateTime(timezone=True); interpret
        # this fixture value as UTC before comparing it with the UTC-aware input.
        if stored_available_at.tzinfo is None:
            stored_available_at = stored_available_at.replace(tzinfo=UTC)
        assert stored_available_at == dt(20)


def test_bar_close_replay_requires_timeframe_and_nonnegative_delay() -> None:
    with make_session() as session:
        service = PointInTimeDataService(session)
        try:
            service.market_records(
                as_of_utc=dt(10),
                instrument="EURUSD",
                availability_mode="bar_close_replay",
            )
        except ValueError as exc:
            assert "timeframe is required" in str(exc)
        else:
            raise AssertionError("replay mode must require a timeframe")

        try:
            service.market_records(
                as_of_utc=dt(10),
                instrument="EURUSD",
                timeframe="M5",
                availability_mode="bar_close_replay",
                replay_delay=timedelta(seconds=-1),
            )
        except ValueError as exc:
            assert "must not be negative" in str(exc)
        else:
            raise AssertionError("negative replay delay must be rejected")

def test_bar_close_replay_excludes_legacy_unclassified_partial_bar() -> None:
    with make_session() as session:
        session.add(
            MarketRecord(
                record_key="legacy-partial",
                revision_no=1,
                record_kind="bar",
                instrument="EURUSD",
                timeframe="M5",
                event_time_utc=dt(0),
                available_at_utc=dt(2),
                open="1.0",
                high="1.2",
                low="0.9",
                close="1.19",
                source="legacy-mt5",
                source_metadata={},
            )
        )
        session.commit()
        rows = PointInTimeDataService(session).market_records(
            as_of_utc=dt(5) + timedelta(seconds=2),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="bar_close_replay",
        )
        assert rows == []


def test_bar_close_replay_selects_first_closed_revision_after_legacy_partial() -> None:
    with make_session() as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="reconciled-bar",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(2),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.19",
                    source="legacy-mt5",
                    source_metadata={},
                ),
                MarketRecord(
                    record_key="reconciled-bar",
                    revision_no=2,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(20),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.1",
                    source="MetaTrader5",
                    source_metadata={"bar_status": "closed"},
                ),
                MarketRecord(
                    record_key="reconciled-bar",
                    revision_no=3,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(30),
                    open="1.0",
                    high="1.3",
                    low="0.9",
                    close="1.2",
                    source="later-correction",
                    source_metadata={"bar_status": "closed"},
                ),
            ]
        )
        session.commit()
        rows = PointInTimeDataService(session).market_records(
            as_of_utc=dt(5) + timedelta(seconds=2),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="bar_close_replay",
        )
        assert len(rows) == 1
        assert rows[0].revision_no == 2
        assert rows[0].close == Decimal("1.1")

def test_observed_market_reads_exclude_unclassified_legacy_bars() -> None:
    with make_session() as session:
        session.add(
            MarketRecord(
                record_key="legacy-observed-partial",
                revision_no=1,
                record_kind="bar",
                instrument="EURUSD",
                timeframe="M5",
                event_time_utc=dt(0),
                available_at_utc=dt(2),
                open="1.0",
                high="1.2",
                low="0.9",
                close="1.19",
                source="legacy-mt5",
                source_metadata={},
            )
        )
        session.commit()
        rows = PointInTimeDataService(session).market_records(
            as_of_utc=dt(10),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="observed",
        )
        assert rows == []


def test_observed_market_reads_latest_available_closed_revision_only() -> None:
    with make_session() as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="observed-reconciled",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(2),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.19",
                    source="legacy-mt5",
                    source_metadata={},
                ),
                MarketRecord(
                    record_key="observed-reconciled",
                    revision_no=2,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(8),
                    open="1.0",
                    high="1.2",
                    low="0.9",
                    close="1.1",
                    source="MetaTrader5",
                    source_metadata={"bar_status": "closed"},
                ),
                MarketRecord(
                    record_key="observed-reconciled",
                    revision_no=3,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=dt(0),
                    available_at_utc=dt(20),
                    open="1.0",
                    high="1.3",
                    low="0.9",
                    close="1.2",
                    source="later-correction",
                    source_metadata={"bar_status": "closed"},
                ),
            ]
        )
        session.commit()
        service = PointInTimeDataService(session)

        before_finalized_revision = service.market_records(
            as_of_utc=dt(5),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="observed",
        )
        after_finalized_revision = service.market_records(
            as_of_utc=dt(10),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="observed",
        )

        assert before_finalized_revision == []
        assert len(after_finalized_revision) == 1
        assert after_finalized_revision[0].revision_no == 2
        assert after_finalized_revision[0].close == Decimal("1.1")

