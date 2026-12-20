"""PostgreSQL-only migration and append-only trigger smoke tests."""
import os
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"),
                                reason="requires PostgreSQL DATABASE_URL")

def test_migration_created_expected_domain_tables() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    names = set(inspect(engine).get_table_names())
    expected = {"instruments", "market_records", "news_sources", "news_article_revisions",
        "news_assessments", "feature_sets", "forecasts", "trade_proposals", "risk_decisions",
        "trading_events", "research_artifacts", "evaluation_runs", "frozen_predictions",
        "dataset_snapshots", "cycle_checkpoints", "durable_jobs", "audit_events", "supervisor_records"}
    assert expected.issubset(names)
    columns = {column["name"] for column in inspect(engine).get_columns("market_records")}
    assert {"tick_volume", "spread_points"}.issubset(columns)
    engine.dispose()

def test_market_records_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as session:
        now = "2026-01-01T00:00:00+00:00"
        session.execute(text("""INSERT INTO market_records
            (record_key,revision_no,record_kind,instrument,event_time_utc,available_at_utc,
             source,quality_flags,tick_volume,spread_points) VALUES
             ('trigger-test',1,'tick','EURUSD',:now,:now,'ci','[]',25,3)"""),
            {"now": now})
        session.commit()
        with pytest.raises(DBAPIError):
            session.execute(text("UPDATE market_records SET source='mutated' WHERE record_key='trigger-test'"))
            session.commit()
        session.rollback()
        result = session.execute(
            text(
                "SELECT source,tick_volume,spread_points FROM market_records "
                "WHERE record_key='trigger-test'"
            )
        ).one()
        assert result.source == "ci"
        assert result.tick_volume == 25
        assert result.spread_points == 3
    engine.dispose()
