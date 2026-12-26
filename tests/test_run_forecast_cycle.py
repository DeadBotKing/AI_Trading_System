from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.data.models import Base, MarketRecord
from scripts.run_forecast_cycle import latest_quote

NOW = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)


def test_latest_quote_uses_availability_time_as_point_in_time_boundary() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        event_time = NOW - timedelta(seconds=2)
        available_at = NOW - timedelta(seconds=1)
        session.add(
            MarketRecord(
                record_key="latest-tick",
                revision_no=1,
                record_kind="tick",
                instrument="EURUSD",
                event_time_utc=event_time,
                available_at_utc=available_at,
                bid=Decimal("1.1000"),
                ask=Decimal("1.1002"),
                source="mt5-test",
                quality_flags=[],
                source_metadata={},
            )
        )
        session.commit()

        quote, as_of = latest_quote(session, instrument="EURUSD", now_utc=NOW)

        assert quote is not None
        assert quote.observed_at_utc == available_at
        assert as_of == available_at
        assert quote.observed_at_utc > event_time
    engine.dispose()


def test_latest_quote_returns_no_quote_when_tick_is_unavailable() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        quote, as_of = latest_quote(session, instrument="EURUSD", now_utc=NOW)
        assert quote is None
        assert as_of == NOW
    engine.dispose()


def test_latest_quote_does_not_use_future_available_tick() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            MarketRecord(
                record_key="future-tick",
                revision_no=1,
                record_kind="tick",
                instrument="EURUSD",
                event_time_utc=NOW,
                available_at_utc=NOW + timedelta(seconds=1),
                bid=Decimal("1.1000"),
                ask=Decimal("1.1002"),
                source="mt5-test",
                quality_flags=[],
                source_metadata={},
            )
        )
        session.commit()
        quote, as_of = latest_quote(session, instrument="EURUSD", now_utc=NOW)
        assert quote is None
        assert as_of == NOW
    engine.dispose()


def test_latest_quote_rejects_quality_flagged_tick() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            MarketRecord(
                record_key="flagged-tick",
                revision_no=1,
                record_kind="tick",
                instrument="EURUSD",
                event_time_utc=NOW,
                available_at_utc=NOW,
                bid=Decimal("1.1000"),
                ask=Decimal("1.1002"),
                source="mt5-test",
                quality_flags=["INVALID_SPREAD"],
                source_metadata={},
            )
        )
        session.commit()
        quote, as_of = latest_quote(session, instrument="EURUSD", now_utc=NOW)
        assert quote is None
        assert as_of == NOW
    engine.dispose()
