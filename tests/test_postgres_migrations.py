"""PostgreSQL-only migration and append-only trigger smoke tests."""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Event, Lock
from uuid import uuid4

import pytest
from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch, Mt5Bar
from app.agents.agent_01_market_data.collector import MarketDataCollector
from app.agents.agent_04_news_intelligence.analysis import NewsIntelligenceAnalyzer
from app.agents.agent_04_news_intelligence.service import NewsIntelligenceService
from app.data.models import (
    AuditEvent,
    DatasetSnapshot,
    FeatureSet,
    Forecast,
    InstrumentContractRevision,
    MarketRecord,
    NewsArticleRevision,
    NewsAssessment,
    NewsSource,
)
from app.data.point_in_time import PointInTimeDataService
from app.domain.contracts import MarketQuote
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import (
    HistoryIngestionReport,
    persist_bars,
    persist_quote,
    persist_symbol_metadata,
)
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"), reason="requires PostgreSQL DATABASE_URL"
)


def test_migration_created_expected_domain_tables() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    names = set(inspect(engine).get_table_names())
    expected = {
        "instruments",
        "instrument_contract_revisions",
        "market_records",
        "news_sources",
        "news_article_revisions",
        "news_assessments",
        "feature_sets",
        "forecasts",
        "trade_proposals",
        "risk_decisions",
        "trading_events",
        "research_artifacts",
        "evaluation_runs",
        "frozen_predictions",
        "dataset_snapshots",
        "cycle_checkpoints",
        "durable_jobs",
        "audit_events",
        "supervisor_records",
    }
    assert expected.issubset(names)
    contract_columns = {
        column["name"] for column in inspect(engine).get_columns("instrument_contract_revisions")
    }
    assert {
        "instrument_id",
        "revision_no",
        "contract_sha256",
        "observed_at_utc",
        "recorded_at_utc",
    }.issubset(contract_columns)
    columns = {column["name"] for column in inspect(engine).get_columns("market_records")}
    assert {"tick_volume", "spread_points", "source_metadata"}.issubset(columns)
    assessment_indexes = {
        index["name"] for index in inspect(engine).get_indexes("news_assessments")
    }
    assert "ix_news_assessment_revision_model_created" in assessment_indexes
    forecast_columns = {column["name"] for column in inspect(engine).get_columns("forecasts")}
    assert {
        "source_snapshot_id",
        "source_feature_set_id",
        "timeframe",
        "forecast_kind",
        "horizon_bars",
        "forecast_sha256",
    }.issubset(forecast_columns)
    engine.dispose()


def test_postgres_instrument_contract_revisions_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    symbol = f"CONTRACT{uuid4().hex[:8]}"
    now = datetime.now(UTC)
    metadata = BrokerSymbolMetadata(
        symbol=symbol,
        description="Contract revision CI fixture",
        base_currency="EUR",
        profit_currency="USD",
        margin_currency="EUR",
        contract_size=Decimal("100000"),
        point=Decimal("0.00001"),
        digits=5,
        tick_size=Decimal("0.00001"),
        tick_value=Decimal("1"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        stops_level_points=10,
        freeze_level_points=0,
        trade_mode=4,
    )

    with Session(engine) as session:
        instrument = persist_symbol_metadata(session, metadata, now_utc=now)
        session.commit()
        revision = session.scalar(
            select(InstrumentContractRevision).where(
                InstrumentContractRevision.instrument_id == instrument.id
            )
        )
        assert revision is not None
        original_hash = revision.contract_sha256
        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE instrument_contract_revisions SET source='mutated' WHERE id=:id"),
                {"id": revision.id},
            )
            session.commit()
        session.rollback()
        stored = session.get(InstrumentContractRevision, revision.id)
        assert stored is not None
        assert stored.source == "MetaTrader5"
        assert stored.contract_sha256 == original_hash

    engine.dispose()


def test_market_records_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as session:
        now = "2026-01-01T00:00:00+00:00"
        # market_records is append-only, so use a fresh key on every run rather
        # than attempting to delete a fixture row after the test.
        record_key = f"trigger-test:{uuid4().hex}"
        session.execute(
            text(
                """INSERT INTO market_records
                (record_key,revision_no,record_kind,instrument,event_time_utc,available_at_utc,
                 source,quality_flags,tick_volume,spread_points) VALUES
                 (:record_key,1,'tick','EURUSD',:now,:now,'ci','[]',25,3)"""
            ),
            {"now": now, "record_key": record_key},
        )
        session.commit()
        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE market_records SET source='mutated' WHERE record_key=:record_key"),
                {"record_key": record_key},
            )
            session.commit()
        session.rollback()
        result = session.execute(
            text(
                "SELECT source,tick_volume,spread_points FROM market_records "
                "WHERE record_key=:record_key"
            ),
            {"record_key": record_key},
        ).one()
        assert result.source == "ci"
        assert result.tick_volume == 25
        assert result.spread_points == 3
    engine.dispose()


def test_postgres_mt5_bar_and_quote_ingestion_is_idempotent() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    symbol = f"CI{uuid4().hex[:12]}"
    now = datetime.now(UTC)
    bar = Mt5Bar(
        instrument=symbol,
        timeframe=Timeframe.M5,
        open_time_utc=now - timedelta(minutes=5),
        available_at_utc=now,
        open=Decimal("1.10000"),
        high=Decimal("1.10100"),
        low=Decimal("1.09900"),
        close=Decimal("1.10050"),
        tick_volume=123,
        spread_points=4,
        real_volume=Decimal("2.5"),
        quality_flags=(),
    )
    quote = MarketQuote(
        instrument=symbol,
        bid=Decimal("1.10040"),
        ask=Decimal("1.10060"),
        observed_at_utc=now - timedelta(seconds=1),
        source="MetaTrader5",
    )
    with Session(engine) as session:
        first_bar = persist_bars(session, [bar])
        second_bar = persist_bars(session, [bar])
        first_quote = persist_quote(session, quote, received_at_utc=now)
        second_quote = persist_quote(session, quote, received_at_utc=now)
        session.commit()
        stored_bar = session.scalar(
            select(MarketRecord).where(MarketRecord.record_key.startswith(f"mt5:{symbol}:M5:"))
        )
        stored_quote = session.scalar(
            select(MarketRecord).where(
                MarketRecord.record_key
                == (f"mt5:{symbol}:tick:{quote.observed_at_utc.isoformat()}")
            )
        )
        assert first_bar.inserted == 1
        assert second_bar.duplicates == 1
        assert first_quote.inserted == 1
        assert second_quote.duplicates == 1
        assert stored_bar is not None
        assert stored_bar.tick_volume == 123
        assert stored_bar.spread_points == 4
        assert stored_bar.volume == Decimal("2.5000000000")
        assert stored_bar.source_metadata["broker_timezone"] == "Europe/Athens"
        assert stored_quote is not None
        assert stored_quote.bid == Decimal("1.1004000000")
        assert stored_quote.ask == Decimal("1.1006000000")
    engine.dispose()


def test_feature_sets_are_unique_and_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(UTC)
    with Session(engine) as session:
        snapshot = DatasetSnapshot(
            snapshot_key=f"feature-ci:{uuid4().hex}",
            snapshot_sha256=uuid4().hex * 2,
            as_of_utc=now,
            created_at_utc=now,
            query_spec={"instrument": "EURUSD"},
            member_manifest=[],
        )
        session.add(snapshot)
        session.flush()
        feature = FeatureSet(
            instrument="EURUSD",
            timeframe=Timeframe.M5.value,
            as_of_utc=now,
            feature_version="quant-test-v1",
            source_snapshot_id=snapshot.id,
            feature_values={"sample_size": 2, "values": {"last_close": "1.1"}},
        )
        session.add(feature)
        session.commit()

        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE feature_sets SET feature_version='mutated' WHERE id=:id"),
                {"id": feature.id},
            )
        session.rollback()

        with pytest.raises(IntegrityError):
            session.add(
                FeatureSet(
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    as_of_utc=now,
                    feature_version="quant-test-v1",
                    source_snapshot_id=snapshot.id,
                    feature_values={"sample_size": 2, "values": {"last_close": "1.1"}},
                )
            )
            session.commit()
        session.rollback()
    engine.dispose()


def test_postgres_closed_bar_reconciliation_is_append_only_and_replay_safe() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    symbol = f"CI{uuid4().hex[:12]}"
    now = datetime.now(UTC)
    open_time = now - timedelta(minutes=10)
    record_key = f"mt5:{symbol}:M5:{open_time.isoformat()}"
    with Session(engine) as session:
        session.add(
            MarketRecord(
                record_key=record_key,
                revision_no=1,
                record_kind="bar",
                instrument=symbol,
                timeframe="M5",
                event_time_utc=open_time,
                available_at_utc=open_time + timedelta(minutes=2),
                open=Decimal("1.10000"),
                high=Decimal("1.10100"),
                low=Decimal("1.09900"),
                close=Decimal("1.10090"),
                source="legacy-mt5",
                quality_flags=[],
                source_metadata={},
            )
        )
        session.commit()

        closed_bar = Mt5Bar(
            instrument=symbol,
            timeframe=Timeframe.M5,
            open_time_utc=open_time,
            available_at_utc=now,
            open=Decimal("1.10000"),
            high=Decimal("1.10100"),
            low=Decimal("1.09900"),
            close=Decimal("1.10050"),
            tick_volume=123,
            spread_points=4,
            real_volume=Decimal("2.5"),
            quality_flags=(),
        )
        reconciled = persist_bars(session, [closed_bar])
        session.commit()
        assert reconciled.inserted == 0
        assert reconciled.revised == 1

        replay = PointInTimeDataService(session).market_records(
            as_of_utc=open_time + timedelta(minutes=5, seconds=2),
            instrument=symbol,
            timeframe="M5",
            availability_mode="bar_close_replay",
        )
        assert len(replay) == 1
        assert replay[0].revision_no == 2
        assert replay[0].close == Decimal("1.1005000000")

        again = persist_bars(session, [closed_bar])
        session.commit()
        assert again.revised == 0
        assert again.duplicates == 1

        history = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key == record_key)
            .order_by(MarketRecord.revision_no)
        ).all()
        assert len(history) == 2
        assert history[0].close == Decimal("1.1009000000")
        assert history[0].source_metadata == {}
        assert history[1].source_metadata["bar_status"] == "closed"
    engine.dispose()


def test_forecasts_are_append_only_and_bound_to_feature_snapshots() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(UTC)
    with Session(engine) as session:
        snapshot = DatasetSnapshot(
            snapshot_key=f"forecast-ci:{uuid4().hex}",
            snapshot_sha256=uuid4().hex * 2,
            as_of_utc=now,
            created_at_utc=now,
            query_spec={
                "agent": "agent_02_quant_analysis",
                "instrument": "EURUSD",
                "timeframe": "M5",
                "feature_version": "quant-v5",
            },
            member_manifest=[],
        )
        session.add(snapshot)
        session.flush()
        feature_set = FeatureSet(
            instrument="EURUSD",
            timeframe="M5",
            as_of_utc=now,
            feature_version="quant-v5",
            source_snapshot_id=snapshot.id,
            feature_values={"as_of_utc": now.isoformat(), "sample_size": 100, "values": {}},
        )
        session.add(feature_set)
        session.flush()
        forecast = Forecast(
            instrument="EURUSD",
            horizon="M5:12b",
            issued_at_utc=now,
            target_time_utc=now + timedelta(hours=1),
            model_version="ci-model-v1",
            forecast_values={"schema_version": "forecast-record-v1", "values": {"direction": "UP"}},
            source_snapshot_id=snapshot.id,
            source_feature_set_id=feature_set.id,
            timeframe="M5",
            forecast_kind="technical",
            horizon_bars=12,
            forecast_sha256=uuid4().hex * 2,
        )
        session.add(forecast)
        session.commit()

        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE forecasts SET model_version='mutated' WHERE id=:id"),
                {"id": forecast.id},
            )
            session.commit()
        session.rollback()
        stored = session.get(Forecast, forecast.id)
        assert stored is not None
        assert stored.model_version == "ci-model-v1"
        assert stored.source_snapshot_id == snapshot.id
        assert stored.source_feature_set_id == feature_set.id
    engine.dispose()


def test_postgres_concurrent_agent_4_assessment_uses_single_model_call() -> None:
    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=5)
    article_key = f"concurrency-ci:{uuid4().hex}"
    now = datetime.now(UTC)
    with Session(engine) as session:
        source = NewsSource(
            source_key=f"concurrency-source:{uuid4().hex}",
            provider="Concurrency CI",
            terms_reference="https://example.test/terms",
            reliability_metadata={
                "source_kind": "news",
                "access_mode": "rss",
                "trust_basis": "unrated",
                "reliability_calibration": "uncalibrated",
            },
        )
        session.add(source)
        session.flush()
        revision = NewsArticleRevision(
            article_key=article_key,
            revision_no=1,
            source_id=source.id,
            published_at_utc=now - timedelta(seconds=5),
            ingested_at_utc=now,
            content_hash=hashlib.sha256(
                b"Concurrency test headline\nPolicy rate remains unchanged."
            ).hexdigest(),
            status="active",
            content_reference=json.dumps(
                {
                    "title": "Concurrency test headline",
                    "summary": "Policy rate remains unchanged.",
                }
            ),
        )
        session.add(revision)
        session.commit()
        revision_id = revision.id

    first_model_call = Event()
    release_first_model_call = Event()
    second_lock_statement = Event()
    call_lock = Lock()
    statement_lock = Lock()
    provider_calls = 0
    lock_statement_count = 0

    class BlockingProvider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            nonlocal provider_calls
            with call_lock:
                provider_calls += 1
                call_number = provider_calls
            if call_number == 1:
                first_model_call.set()
                if not release_first_model_call.wait(timeout=20):
                    raise TimeoutError("test did not release the first model call")
            return {
                "entities": ["Central Bank"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.2",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "source_reliability": "0.9",
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    analyzer = NewsIntelligenceAnalyzer(
        BlockingProvider(),  # type: ignore[arg-type]
        model_version="postgres-concurrency-test-v1",
    )

    def observe_lock_statement(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        nonlocal lock_statement_count
        if "FOR UPDATE" in statement.upper():
            with statement_lock:
                lock_statement_count += 1
                if lock_statement_count >= 2:
                    second_lock_statement.set()

    from sqlalchemy import event

    event.listen(engine, "before_cursor_execute", observe_lock_statement)

    def analyze_in_own_transaction() -> bool:
        with Session(engine) as session:
            result = NewsIntelligenceService(session, analyzer).analyze_available(
                as_of_utc=now + timedelta(seconds=1),
                article_keys=[article_key],
            )
            session.commit()
            assert len(result) == 1
            return result[0].reused_existing

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(analyze_in_own_transaction)
            assert first_model_call.wait(timeout=15)
            second = executor.submit(analyze_in_own_transaction)
            assert second_lock_statement.wait(timeout=15)
            release_first_model_call.set()
            first_reused = first.result(timeout=15)
            second_reused = second.result(timeout=15)

        assert first_reused is False
        assert second_reused is True
        assert provider_calls == 1
        with Session(engine) as session:
            count = session.scalar(
                select(NewsAssessment).where(NewsAssessment.article_revision_id == revision_id)
            )
            assert count is not None
            assert count.id is not None
            assessments = session.scalars(
                select(NewsAssessment).where(NewsAssessment.article_revision_id == revision_id)
            ).all()
            assert len(assessments) == 1
    finally:
        release_first_model_call.set()
        event.remove(engine, "before_cursor_execute", observe_lock_statement)
        engine.dispose()


def test_postgres_concurrent_distinct_news_revisions_are_both_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Barrier

    from app.agents.agent_03_news_collector.rss import NewsSourceConfig, parse_feed
    from app.agents.agent_03_news_collector.service import persist_articles
    from app.data.repositories import NewsRepository

    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=5)
    now = datetime.now(UTC)
    published_at = now - timedelta(minutes=1)
    config = NewsSourceConfig(
        source_key=f"concurrent-revision:{uuid4().hex}",
        provider="Concurrent revision CI",
        feed_url="https://feed.example.test/rss.xml",
        allowed_hosts=("feed.example.test",),
        terms_reference="https://feed.example.test/terms",
    )

    def payload(summary: str) -> bytes:
        return (
            '<?xml version="1.0"?><rss version="2.0"><channel><item>'
            "<title>Concurrent correction headline</title>"
            "<guid>same-article-guid</guid>"
            f"<description>{summary}</description>"
            f"<pubDate>{published_at.isoformat()}</pubDate>"
            "</item></channel></rss>"
        ).encode()

    initial = parse_feed(
        config,
        payload("Initial article body."),
        ingested_at_utc=now - timedelta(seconds=1),
    )
    correction_a = parse_feed(config, payload("Correction from worker A."), ingested_at_utc=now)
    correction_b = parse_feed(config, payload("Correction from worker B."), ingested_at_utc=now)
    assert correction_a[0].article_key == correction_b[0].article_key
    assert correction_a[0].content_hash != correction_b[0].content_hash

    with Session(engine) as session:
        initial_report = persist_articles(session, config, initial)
        session.commit()
        assert initial_report.inserted == 1

    original_append = NewsRepository.append_revision
    both_workers_ready = Barrier(2)

    def synchronize_competing_revision(
        repository: NewsRepository, article: NewsArticleRevision
    ) -> NewsArticleRevision:
        if article.revision_no == 2:
            both_workers_ready.wait(timeout=20)
        return original_append(repository, article)

    monkeypatch.setattr(NewsRepository, "append_revision", synchronize_competing_revision)

    def persist_in_own_transaction(article) -> object:
        with Session(engine) as session:
            report = persist_articles(session, config, (article,))
            session.commit()
            return report

    with ThreadPoolExecutor(max_workers=2) as executor:
        worker_a = executor.submit(persist_in_own_transaction, correction_a[0])
        worker_b = executor.submit(persist_in_own_transaction, correction_b[0])
        report_a = worker_a.result(timeout=30)
        report_b = worker_b.result(timeout=30)

    assert report_a.inserted == report_b.inserted == 1
    assert report_a.revisions == report_b.revisions == 1
    assert report_a.unchanged == report_b.unchanged == 0

    with Session(engine) as session:
        revisions = session.scalars(
            select(NewsArticleRevision)
            .where(NewsArticleRevision.article_key == correction_a[0].article_key)
            .order_by(NewsArticleRevision.revision_no)
        ).all()
        assert [revision.revision_no for revision in revisions] == [1, 2, 3]
        assert {revision.content_hash for revision in revisions[1:]} == {
            correction_a[0].content_hash,
            correction_b[0].content_hash,
        }

    engine.dispose()


def test_postgres_concurrent_agent_2_feature_persistence_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two independent workers must converge on one immutable snapshot and feature set."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.agents.agent_02_quant_analysis.indicators import FEATURE_VERSION
    from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
    from app.data.snapshots import SnapshotService, canonical_sha256, market_record_snapshot_member

    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=5)
    symbol = f"QCI{uuid4().hex[:10]}"
    start = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(hours=2)
    as_of = start + timedelta(minutes=5 * 60)
    with Session(engine) as seed_session:
        seed_session.add_all(
            [
                MarketRecord(
                    record_key=f"quant-concurrency:{symbol}:{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument=symbol,
                    timeframe=Timeframe.M5.value,
                    event_time_utc=start + timedelta(minutes=5 * index),
                    available_at_utc=start + timedelta(minutes=5 * (index + 1)),
                    open=Decimal(100 + index),
                    high=Decimal(102 + index),
                    low=Decimal(99 + index),
                    close=Decimal(101 + index),
                    source="postgres-concurrency-ci",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                )
                for index in range(60)
            ]
        )
        seed_session.commit()

    both_snapshot_lookups_ready = Barrier(2)
    original_scalar = Session.scalar

    def synchronize_initial_snapshot_lookup(
        session: Session,
        statement: object,
        *args: object,
        **kwargs: object,
    ) -> object:
        result = original_scalar(session, statement, *args, **kwargs)
        sql = str(statement)
        if (
            "FROM dataset_snapshots" in sql
            and "dataset_snapshots.snapshot_key" in sql
            and not session.info.get("agent_02_snapshot_lookup_synchronized")
        ):
            session.info["agent_02_snapshot_lookup_synchronized"] = True
            both_snapshot_lookups_ready.wait(timeout=20)
        return result

    monkeypatch.setattr(Session, "scalar", synchronize_initial_snapshot_lookup)

    def persist_in_own_transaction(boundary: datetime = as_of) -> tuple[int, int, int]:
        with Session(engine) as session:
            result = QuantAnalysisService(session).analyze_and_persist(
                instrument=symbol,
                timeframe=Timeframe.M5,
                as_of_utc=boundary,
            )
            session.commit()
            return result.snapshot_id, result.feature_set_id, result.features.sample_size

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(persist_in_own_transaction)
            second = executor.submit(persist_in_own_transaction)
            first_result = first.result(timeout=30)
            second_result = second.result(timeout=30)

        assert first_result == second_result
        snapshot_id, feature_set_id, sample_size = first_result
        assert sample_size == 60

        # Restrict the snapshot barrier to the two-worker race above. Snapshot
        # preparation below is intentionally single-worker and must not wait
        # for a second participant.
        monkeypatch.undo()
        original_scalar = Session.scalar

        # The first phase deterministically exercises the unique-key race for
        # DatasetSnapshot. Keep all append-only rows intact. Prepare a second
        # immutable snapshot at a later as-of boundary so the FeatureSet race
        # can be isolated without deleting or mutating historical data.
        first_snapshot_id = snapshot_id
        first_feature_set_id = feature_set_id
        second_as_of = as_of + timedelta(minutes=5)
        query_spec = {
            "agent": "agent_02_quant_analysis",
            "manifest_version": "market-member-v1",
            "instrument": symbol,
            "timeframe": Timeframe.M5.value,
            "availability_mode": "observed",
            "replay_delay_seconds": 0.0,
            "support_resistance_window": 20,
            "feature_version": FEATURE_VERSION,
        }
        with Session(engine) as snapshot_session:
            records, _ = QuantAnalysisService(snapshot_session)._load_closed_bars(
                instrument=symbol,
                timeframe=Timeframe.M5,
                as_of_utc=second_as_of,
                availability_mode="observed",
                replay_delay=timedelta(seconds=2),
            )
            snapshot_identity = canonical_sha256(
                {"as_of_utc": second_as_of.isoformat(), "query_spec": query_spec}
            )
            prepared_snapshot = SnapshotService(snapshot_session).get_or_create(
                snapshot_key=f"quant:{snapshot_identity}",
                as_of_utc=second_as_of,
                query_spec=query_spec,
                members=[market_record_snapshot_member(record) for record in records],
            )
            prepared_snapshot_id = prepared_snapshot.id
            snapshot_session.commit()

        both_feature_lookups_ready = Barrier(2)

        def synchronize_initial_feature_lookup(
            session: Session,
            statement: object,
            *args: object,
            **kwargs: object,
        ) -> object:
            result = original_scalar(session, statement, *args, **kwargs)
            sql = str(statement)
            if (
                "FROM feature_sets" in sql
                and "feature_sets.source_snapshot_id" in sql
                and not session.info.get("agent_02_feature_lookup_synchronized")
            ):
                session.info["agent_02_feature_lookup_synchronized"] = True
                both_feature_lookups_ready.wait(timeout=20)
            return result

        monkeypatch.setattr(Session, "scalar", synchronize_initial_feature_lookup)
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(persist_in_own_transaction, second_as_of)
            second = executor.submit(persist_in_own_transaction, second_as_of)
            first_result = first.result(timeout=30)
            second_result = second.result(timeout=30)

        assert first_result == second_result
        snapshot_id, feature_set_id, sample_size = first_result
        assert sample_size == 60
        assert snapshot_id == prepared_snapshot_id
        assert snapshot_id != first_snapshot_id
        assert feature_set_id != first_feature_set_id
        with Session(engine) as verification:
            snapshot = verification.get(DatasetSnapshot, snapshot_id)
            features = verification.scalars(
                select(FeatureSet).where(
                    FeatureSet.source_snapshot_id == snapshot_id,
                    FeatureSet.id == feature_set_id,
                )
            ).all()
            assert snapshot is not None
            assert len(features) == 1
            assert SnapshotService.verify(snapshot)
            assert features[0].source_snapshot_id == snapshot_id
            assert verification.get(DatasetSnapshot, first_snapshot_id) is not None
            assert verification.get(FeatureSet, first_feature_set_id) is not None
    finally:
        engine.dispose()


def test_postgres_news_assessments_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(UTC)
    with Session(engine) as session:
        source = NewsSource(
            source_key=f"assessment-immutable:{uuid4().hex}",
            provider="Agent 4 append-only CI",
            terms_reference="https://example.test/terms",
            reliability_metadata={"trust_basis": "unrated"},
        )
        session.add(source)
        session.flush()
        revision = NewsArticleRevision(
            article_key=f"{source.source_key}:article",
            revision_no=1,
            source_id=source.id,
            published_at_utc=now - timedelta(seconds=1),
            ingested_at_utc=now,
            content_hash="a" * 64,
            status="active",
            content_reference=json.dumps(
                {"title": "Append-only assessment fixture", "summary": "Fixture"}
            ),
        )
        session.add(revision)
        session.flush()
        assessment = NewsAssessment(
            article_revision_id=revision.id,
            model_version="append-only-ci-v1",
            assessment={"direction": "unknown", "analysis_status": "abstained"},
            created_at_utc=now,
        )
        session.add(assessment)
        session.commit()
        assessment_id = assessment.id

        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE news_assessments SET model_version='mutated' WHERE id=:id"),
                {"id": assessment_id},
            )
            session.commit()
        session.rollback()

        with pytest.raises(DBAPIError):
            session.execute(
                text("DELETE FROM news_assessments WHERE id=:id"),
                {"id": assessment_id},
            )
            session.commit()
        session.rollback()

        stored = session.get(NewsAssessment, assessment_id)
        assert stored is not None
        assert stored.model_version == "append-only-ci-v1"
        assert stored.assessment["direction"] == "unknown"

    engine.dispose()


def test_postgres_audit_events_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as session:
        row = AuditEvent(
            actor="agent_01_market_data",
            event_type="market_data.collection.started",
            correlation_id=f"audit-ci-{uuid4().hex}",
            occurred_at_utc=datetime.now(UTC),
            payload={"collection_run_id": uuid4().hex},
        )
        session.add(row)
        session.commit()
        original_type = row.event_type
        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE audit_events SET event_type='MUTATED' WHERE id=:id"),
                {"id": row.id},
            )
            session.commit()
        session.rollback()
        stored = session.get(AuditEvent, row.id)
        assert stored is not None
        assert stored.event_type == original_type
    engine.dispose()


def test_agent_01_audit_session_is_independent_of_postgres_caller_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.agents.agent_01_market_data.collector as collector_module

    engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=5)
    audit_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    symbol = f"AUDIT{uuid4().hex[:10]}"
    metadata = BrokerSymbolMetadata(
        symbol=symbol,
        description=None,
        base_currency=None,
        profit_currency=None,
        margin_currency=None,
        contract_size=None,
        point=None,
        digits=None,
        tick_size=None,
        tick_value=None,
        volume_min=None,
        volume_max=None,
        volume_step=None,
        stops_level_points=None,
        freeze_level_points=None,
        trade_mode=None,
    )

    def fake_fetch(client, requested_symbol, timeframe, *, max_bars):
        # The independently committed start event must be visible before broker I/O.
        with audit_factory() as audit_session:
            started = audit_session.scalar(
                select(AuditEvent)
                .where(AuditEvent.event_type == "market_data.collection.started")
                .order_by(AuditEvent.id.desc())
            )
            assert started is not None
            assert started.payload["symbols"] == [symbol]
        return metadata, HistoryBatch(
            instrument=requested_symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fake_persist(session, requested_symbol, timeframe, metadata_arg, batch):
        return HistoryIngestionReport(
            instrument=requested_symbol,
            timeframe=timeframe,
            requested_max_bars=batch.requested_max_bars,
            terminal_max_bars=batch.terminal_max_bars,
            returned_bars=0,
            inserted_bars=0,
            revised_bars=0,
            duplicate_bars=0,
            rejected_bars=0,
            oldest_open_time_utc=None,
            newest_open_time_utc=None,
            limit_reached=False,
            quality_flagged_bars=0,
            gap_candidates=(),
        )

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    monkeypatch.setattr(collector_module, "persist_history_batch", fake_persist)
    collector = MarketDataCollector(client=object(), audit_session_factory=audit_factory)  # type: ignore[arg-type]

    with Session(engine) as caller_session:
        report = collector.collect(
            caller_session,
            symbols=(symbol,),
            timeframes=(Timeframe.M5,),
            max_bars=10,
        )[0]
        run_id = report.collection_run_id
        assert run_id is not None
        caller_session.rollback()

    with Session(engine) as verification:
        events = verification.scalars(
            select(AuditEvent).where(AuditEvent.correlation_id == run_id).order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "market_data.collection.started",
            "market_data.collection.staged",
            "market_data.collection.rolled_back",
        ]
        assert events[1].payload["persistence_status"] == "staged_in_caller_transaction"
    engine.dispose()


def test_postgres_dataset_snapshots_are_append_only() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(UTC)
    with Session(engine) as session:
        snapshot = DatasetSnapshot(
            snapshot_key=f"snapshot-append-only-ci:{uuid4().hex}",
            snapshot_sha256=hashlib.sha256(uuid4().bytes).hexdigest(),
            as_of_utc=now,
            created_at_utc=now,
            query_spec={"agent": "agent_02_quant_analysis", "feature_version": "quant-v5"},
            member_manifest=[],
        )
        session.add(snapshot)
        session.commit()

        with pytest.raises(DBAPIError):
            session.execute(
                text("UPDATE dataset_snapshots SET snapshot_sha256=:digest WHERE id=:id"),
                {"digest": hashlib.sha256(uuid4().bytes).hexdigest(), "id": snapshot.id},
            )
            session.commit()
        session.rollback()

        with pytest.raises(DBAPIError):
            session.execute(
                text("DELETE FROM dataset_snapshots WHERE id=:id"),
                {"id": snapshot.id},
            )
            session.commit()
        session.rollback()

        stored = session.get(DatasetSnapshot, snapshot.id)
        assert stored is not None
        assert stored.snapshot_sha256 == snapshot.snapshot_sha256
    engine.dispose()


@pytest.mark.parametrize("close_session", (False, True))
def test_postgres_news_feed_audit_survives_caller_rollback(close_session: bool) -> None:
    from app.agents.agent_03_news_collector.health import load_news_source_health
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.rss import NewsSourceConfig
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine(os.environ["DATABASE_URL"])
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    source_key = f"pg_news_audit_{uuid4().hex}"
    config = NewsSourceConfig(
        source_key=source_key,
        provider="PostgreSQL audit fixture",
        feed_url="https://news.example.test/rss.xml",
        allowed_hosts=("news.example.test",),
        terms_reference="https://news.example.test/terms",
    )
    payload = (
        b'<rss version="2.0"><channel><item><title>Audit fixture</title>'
        b"<link>https://news.example.test/story/1</link><guid>pg-audit-fixture-1</guid>"
        b"<pubDate>Thu, 01 Jan 2026 10:00:00 GMT</pubDate>"
        b"<description>Independent audit lifecycle fixture.</description>"
        b"</item></channel></rss>"
    )
    with factory() as caller:
        batch = NewsCollectorRunner(
            caller,
            NewsSourceRegistry((config,)),
            audit_session_factory=factory,
        ).collect_all(
            fetcher=lambda url, timeout, limit, hosts: payload,
            ingested_at_utc=datetime(2026, 1, 1, 10, 5, tzinfo=UTC),
            retry_attempts=0,
        )
        if close_session:
            caller.close()
        else:
            caller.rollback()

    with factory() as verification:
        events = verification.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == batch.run_id)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.staged",
            "news.feed.rolled_back",
        ]
        assert (
            verification.scalar(select(NewsSource).where(NewsSource.source_key == source_key))
            is None
        )
        source_health = {
            item.source_key: item for item in load_news_source_health(verification, limit=5)
        }
        assert source_health[source_key].status == "rolled_back"
    engine.dispose()


def test_postgres_durable_queue_skip_locked_and_reclaims_expired_lease() -> None:
    from app.data.repositories import DurableJobRepository

    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(UTC)
    idempotency_key = f"queue-ci:{uuid4().hex}"
    with Session(engine) as seed:
        row = DurableJobRepository(seed).enqueue(
            job_type="queue.integration",
            idempotency_key=idempotency_key,
            payload={"source": "postgres-ci"},
            available_at_utc=now - timedelta(seconds=1),
        )
        seed.commit()
        job_id = row.id

    with Session(engine) as first_worker, Session(engine) as second_worker:
        first_repo = DurableJobRepository(first_worker)
        second_repo = DurableJobRepository(second_worker)
        first_claim = first_repo.claim(now_utc=now, lease=timedelta(seconds=30))
        assert first_claim is not None
        assert first_claim.id == job_id
        assert first_claim.attempts == 1

        # The first transaction holds the row lock. PostgreSQL SKIP LOCKED
        # must let the second worker return immediately without double-claim.
        assert second_repo.claim(now_utc=now) is None
        first_worker.commit()

        recovered = second_repo.claim(now_utc=now + timedelta(seconds=30))
        assert recovered is not None
        assert recovered.id == job_id
        assert recovered.attempts == 2
        second_worker.commit()

    engine.dispose()
