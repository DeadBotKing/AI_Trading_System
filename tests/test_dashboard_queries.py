from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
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
from app.data.models import (
    AuditEvent,
    Base,
    CycleCheckpointRecord,
    DailyRiskState,
    DatasetSnapshot,
    DurableJob,
    EvaluationRun,
    FeatureSet,
    Forecast,
    FrozenPrediction,
    MarketRecord,
    NewsArticleRevision,
    NewsAssessment,
    NewsSource,
    ResearchArtifact,
    RiskDecisionRecord,
    SupervisorRecord,
    TradeProposalRecord,
    TradingEvent,
)
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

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



def test_dashboard_query_layer_reads_linked_operational_records() -> None:
    engine, session = _session()
    try:
        source = NewsSource(source_key="test-feed", provider="unit-test")
        session.add(source)
        session.flush()
        revision = NewsArticleRevision(
            article_key="https://example.test/article",
            revision_no=1,
            source_id=source.id,
            published_at_utc=NOW,
            ingested_at_utc=NOW,
            language="en",
            url="https://example.test/article",
            content_hash="a" * 64,
            status="active",
        )
        session.add(revision)
        session.flush()
        session.add(
            NewsAssessment(
                article_revision_id=revision.id,
                model_version="agent-04-test",
                assessment={"sentiment": "positive"},
                created_at_utc=NOW,
            )
        )

        proposal_hash = "b" * 64
        session.add(
            TradeProposalRecord(
                correlation_id="dashboard-cycle",
                proposal_sha256=proposal_hash,
                instrument="EURUSD",
                decision="BUY",
                payload={"action": "BUY"},
                created_at_utc=NOW,
            )
        )
        session.add(
            RiskDecisionRecord(
                proposal_sha256=proposal_hash,
                approved=True,
                reason_codes=[],
                payload={"approved": True},
                created_at_utc=NOW,
            )
        )
        session.add(
            DailyRiskState(
                account_login="123456",
                account_server="Demo-Server",
                trading_date=date(2026, 12, 26),
                opening_balance=Decimal("10000"),
                opening_equity=Decimal("10000"),
                peak_equity=Decimal("10000"),
                last_equity=Decimal("10000"),
                updated_at_utc=NOW,
            )
        )
        session.add(
            TradingEvent(
                event_kind="submitted",
                idempotency_key="dashboard-order-1",
                correlation_id="dashboard-cycle",
                broker_ticket="ticket-1",
                occurred_at_utc=NOW,
                payload={"demo": True},
            )
        )

        snapshot = DatasetSnapshot(
            snapshot_key="dashboard-snapshot",
            snapshot_sha256="c" * 64,
            as_of_utc=NOW,
            created_at_utc=NOW,
            query_spec={"instrument": "EURUSD", "timeframe": "M5"},
            member_manifest=[],
        )
        session.add(snapshot)
        session.flush()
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
        session.add(
            Forecast(
                instrument="EURUSD",
                horizon="M5:12b",
                issued_at_utc=NOW,
                target_time_utc=NOW + timedelta(hours=1),
                model_version="agent-05-test",
                forecast_values={
                    "schema_version": "forecast-record-v1",
                    "feature_version": "quant-v5",
                    "source_snapshot_id": snapshot.id,
                    "source_feature_set_id": feature_set.id,
                    "values": {"direction": "UP"},
                },
                source_snapshot_id=snapshot.id,
                source_feature_set_id=feature_set.id,
                timeframe="M5",
                forecast_kind="technical",
                horizon_bars=12,
                forecast_sha256="g" * 64,
            )
        )
        evaluation = EvaluationRun(
            run_key="dashboard-backtest",
            dataset_snapshot_id=snapshot.id,
            protocol_version="walk-forward-v1",
            seed=7,
            status="completed",
            payload={"net_pnl": "12.5"},
        )
        session.add(evaluation)
        session.flush()
        session.add(
            FrozenPrediction(
                evaluation_run_id=evaluation.id,
                prediction_hash="d" * 64,
                frozen_at_utc=NOW,
                payload={"action": "BUY"},
            )
        )
        session.add(
            ResearchArtifact(
                artifact_kind="candidate",
                version_key="candidate-v1",
                artifact_sha256="e" * 64,
                parent_version_key=None,
                status="proposed",
                payload={"strategy": "test"},
                created_at_utc=NOW,
            )
        )
        session.add(
            SupervisorRecord(
                record_kind="pre_trade_review",
                decision_snapshot_hash=proposal_hash,
                stage="pre_trade",
                content_hash="f" * 64,
                created_at_utc=NOW,
                payload={"summary": "advisory review"},
            )
        )
        session.add(
            AuditEvent(
                actor="agent_08_risk_portfolio",
                event_type="RISK_DECISION_RECORDED",
                correlation_id="dashboard-cycle",
                occurred_at_utc=NOW,
                payload={"approved": True},
            )
        )
        session.add(
            DurableJob(
                job_type="news.collect",
                idempotency_key="dashboard-job-1",
                status="queued",
                available_at_utc=NOW,
                payload={},
            )
        )
        session.add(
            CycleCheckpointRecord(
                correlation_id="dashboard-cycle",
                state="COMPLETE",
                version=9,
                last_event="RECONCILED",
                updated_at_utc=NOW,
                reason=None,
            )
        )
        session.commit()

        forecast_rows = forecasts(session)
        assert forecast_rows[0]["timeframe"] == "M5"
        assert forecast_rows[0]["forecast_kind"] == "technical"
        assert forecast_rows[0]["horizon_bars"] == 12
        assert forecast_rows[0]["source_snapshot_id"] == snapshot.id
        assert forecast_rows[0]["source_feature_set_id"] == feature_set.id
        assert forecast_rows[0]["forecast_sha256"] == "g" * 64

        news = news_revisions(session)
        assert news[0]["source_key"] == "test-feed"
        assert news[0]["assessment"]["assessment"]["sentiment"] == "positive"

        decision_rows = decisions(session)
        assert decision_rows[0]["risk"]["approved"] is True
        assert risk_snapshot(session)["daily_states"][0]["account_login"] == "123456"
        assert execution_events(session)[0]["broker_ticket"] == "ticket-1"
        assert backtest_runs(session)[0]["frozen_prediction_count"] == 1
        assert research_artifacts(session)[0]["version_key"] == "candidate-v1"
        assert supervisor_reviews(session)[0]["stage"] == "pre_trade"
        assert audit_events(session)[0]["event_type"] == "RISK_DECISION_RECORDED"

        activity = agent_activity(session)
        assert activity["durable_job_counts"] == [
            {"job_type": "news.collect", "status": "queued", "count": 1}
        ]
        assert activity["cycle_checkpoints"][0]["state"] == "COMPLETE"
    finally:
        session.close()
        engine.dispose()
