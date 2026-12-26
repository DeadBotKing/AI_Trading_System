from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.dashboard.queries import (
    agent_activity,
    audit_events,
    backtest_runs,
    decisions,
    execution_events,
    forecasts,
    market_records,
    news_revisions,
    research_artifacts,
    risk_snapshot,
    settings_snapshot,
    supervisor_reviews,
)
from app.data.models import Base, MarketRecord


NOW = datetime(2026, 12, 26, 6, 0, tzinfo=UTC)


def _session() -> tuple[Engine, Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_dashboard_query_layer_handles_empty_persistence_tables() -> None:
    engine, session = _session()
    try:
        assert market_records(session) == []
        assert news_revisions(session) == []
        assert forecasts(session) == []
        assert decisions(session) == []
        assert risk_snapshot(session) == {"daily_states": [], "decisions": []}
        assert execution_events(session) == []
        assert backtest_runs(session) == []
        assert research_artifacts(session) == []
        assert supervisor_reviews(session) == []
        assert audit_events(session) == []
        activity = agent_activity(session)
        assert activity["durable_job_counts"] == []
        assert activity["cycle_checkpoints"] == []
        assert "not_persisted" in activity["agent_run_detail"]
    finally:
        session.close()
        engine.dispose()


def test_market_query_filters_symbol_and_timeframe_and_serializes_decimals() -> None:
    engine, session = _session()
    try:
        session.add_all(
            [
                MarketRecord(
                    record_key="EURUSD-M5-1",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=NOW,
                    available_at_utc=NOW,
                    open=Decimal("1.10000"),
                    high=Decimal("1.10100"),
                    low=Decimal("1.09900"),
                    close=Decimal("1.10050"),
                    source="unit-test",
                    quality_flags=[],
                ),
                MarketRecord(
                    record_key="XAUUSD-H1-1",
                    revision_no=1,
                    record_kind="bar",
                    instrument="XAUUSD",
                    timeframe="H1",
                    event_time_utc=NOW,
                    available_at_utc=NOW,
                    open=Decimal("2000"),
                    high=Decimal("2005"),
                    low=Decimal("1995"),
                    close=Decimal("2002"),
                    source="unit-test",
                    quality_flags=[],
                ),
            ]
        )
        session.commit()
        rows = market_records(session, instrument="EURUSD", timeframe="M5")
        assert len(rows) == 1
        assert rows[0]["instrument"] == "EURUSD"
        assert rows[0]["timeframe"] == "M5"
        assert rows[0]["close"] == "1.1005000000"
        assert rows[0]["available_at_utc"] == NOW.isoformat()
    finally:
        session.close()
        engine.dispose()


def test_dashboard_query_limits_are_bounded() -> None:
    engine, session = _session()
    try:
        with pytest.raises(ValueError, match="between 1 and 200"):
            market_records(session, limit=0)
        with pytest.raises(ValueError, match="between 1 and 200"):
            audit_events(session, limit=201)
    finally:
        session.close()
        engine.dispose()


def test_settings_snapshot_never_returns_credentials_or_api_keys() -> None:
    snapshot = settings_snapshot(
        {
            "TRADING_MODE": "demo",
            "LIVE_TRADING_ENABLED": "false",
            "MT5_TIMEFRAMES": "M5,H1",
            "LOCAL_LLM_MODEL": "local-model",
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_API_KEY": "must-not-leak",
            "MT5_READ_API_TOKEN": "must-not-leak-either",
        },
        enabled_instruments=("EURUSD", "XAUUSD"),
    )
    serialized = repr(snapshot)
    assert "must-not-leak" not in serialized
    assert snapshot["enabled_instruments"] == ["EURUSD", "XAUUSD"]
    assert snapshot["timeframes"] == ["M5", "H1"]
    assert snapshot["broker_credentials"] == "not_exposed"
