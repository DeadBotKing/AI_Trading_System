"""Integration tests for the first M4 implementations (Agents 1–4)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_01_market_data.collector import MarketDataCollector
from app.agents.agent_02_quant_analysis.indicators import PriceBar, calculate_features
from app.agents.agent_03_news_collector.rss import (
    NewsFeedError,
    NewsSourceConfig,
    parse_feed,
)
from app.agents.agent_03_news_collector.service import collect_feed, ingest_feed
from app.agents.agent_04_news_intelligence.analysis import NewsIntelligenceAnalyzer
from app.agents.agent_04_news_intelligence.service import NewsIntelligenceService
from app.data.models import (
    Base,
    Instrument,
    InstrumentContractRevision,
    MarketRecord,
    NewsArticleRevision,
    NewsAssessment,
    NewsSource,
)
from app.domain.enums import Timeframe
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


def test_agent_1_rejects_empty_collection_request_before_io() -> None:
    collector = MarketDataCollector(client=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="must not be empty"):
        collector.collect(object(), symbols=(), timeframes=(Timeframe.M5,))  # type: ignore[arg-type]


def test_agent_2_calculates_features_from_chronological_closed_bars() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    bars = tuple(
        PriceBar(
            open_time_utc=start + timedelta(minutes=5 * index),
            open=Decimal(100 + index),
            high=Decimal(102 + index),
            low=Decimal(99 + index),
            close=Decimal(101 + index),
        )
        for index in range(60)
    )
    result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert result.feature_version == "quant-v5"
    assert result.sample_size == 60
    assert result.values["sma_20"] == Decimal("150.5")
    assert result.values["rsi_14"] == Decimal(100)
    assert result.values["market_regime"] == "uptrend"
    assert result.values["atr_14"] == Decimal(3)
    assert len(result.warnings) == 1
    assert result.warnings[0].startswith("INSUFFICIENT_WARMUP:")
    assert "ichimoku_senkou_span_a_visible" in result.warnings[0]
    assert "ichimoku_senkou_span_b_visible" in result.warnings[0]
    assert result.values["ichimoku_senkou_span_a_visible"] is None
    assert result.values["ichimoku_senkou_span_b_visible"] is None
    assert result.values["support_window"] == Decimal(139)
    assert result.values["resistance_window"] == Decimal(161)
    assert result.values["bar_gap_count"] == Decimal(0)
    assert result.values["data_quality_status"] == "clean"


def test_agent_2_classifies_downtrend_and_range_regimes() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    downtrend_bars = tuple(
        PriceBar(
            open_time_utc=start + timedelta(minutes=5 * index),
            open=Decimal(200 - index),
            high=Decimal(202 - index),
            low=Decimal(199 - index),
            close=Decimal(201 - index),
        )
        for index in range(60)
    )
    downtrend = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=downtrend_bars,
        as_of_utc=downtrend_bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert downtrend.values["market_regime"] == "downtrend"

    range_bars = tuple(
        PriceBar(
            open_time_utc=start + timedelta(minutes=5 * index),
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
        )
        for index in range(60)
    )
    range_result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=range_bars,
        as_of_utc=range_bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert range_result.values["market_regime"] == "range_or_transition"


def test_agent_2_rejects_non_chronological_bars() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    bars = (
        PriceBar(now, Decimal(10), Decimal(11), Decimal(9), Decimal(10)),
        PriceBar(now - timedelta(minutes=5), Decimal(10), Decimal(11), Decimal(9), Decimal(10)),
    )
    with pytest.raises(ValueError, match="chronological"):
        calculate_features(instrument="EURUSD", timeframe=Timeframe.M5, bars=bars, as_of_utc=now)


def test_agent_2_rejects_bars_after_as_of_boundary() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    bars = (
        PriceBar(now, Decimal(10), Decimal(11), Decimal(9), Decimal(10)),
        PriceBar(now + timedelta(minutes=5), Decimal(10), Decimal(9), Decimal(11), Decimal(10)),
    )
    with pytest.raises(ValueError, match="future bars"):
        calculate_features(instrument="EURUSD", timeframe=Timeframe.M5, bars=bars, as_of_utc=now)


def _news_config() -> NewsSourceConfig:
    return NewsSourceConfig(
        source_key="fixture",
        provider="Fixture Wire",
        feed_url="https://news.example.test/rss.xml",
        allowed_hosts=("news.example.test",),
        terms_reference="https://news.example.test/terms",
    )


def _rss(summary: str = "Policy rate remains unchanged.") -> bytes:
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><item>'
        "<title>Central bank statement</title>"
        "<guid>fixture-central-bank-1</guid>"
        f"<description>{summary}</description>"
        "<link>https://news.example.test/story/1</link>"
        "<pubDate>Mon, 21 Dec 2026 10:00:00 +0000</pubDate>"
        "</item></channel></rss>"
    ).encode()


def test_agent_3_parses_rss_and_preserves_publication_and_ingestion_times() -> None:
    ingested = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)
    articles = parse_feed(_news_config(), _rss(), ingested_at_utc=ingested)
    assert len(articles) == 1
    assert articles[0].published_at_utc == datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    assert articles[0].ingested_at_utc == ingested
    assert len(articles[0].content_hash) == 64


def test_agent_3_hashes_the_normalized_summary_that_it_persists() -> None:
    raw_summary = "  Policy   rate\n remains   unchanged.  "
    payload = _rss(raw_summary)
    article = parse_feed(
        _news_config(),
        payload,
        ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )[0]

    assert article.summary == "Policy rate remains unchanged."
    from app.domain.contracts import NewsArticleContentV2

    expected = NewsArticleContentV2(
        article_key=article.article_key,
        revision_no=1,
        title=article.title,
        summary=article.summary,
        url=article.url,
        language=article.language,
        published_at_utc=article.published_at_utc,
        source_context=article.source_context,
    ).content_sha256
    assert article.content_hash == expected


def test_agent_03_metadata_only_article_correction_creates_new_revision() -> None:
    import json

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    first_ingested = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)
    second_ingested = first_ingested + timedelta(minutes=1)
    first_payload = _rss()
    second_payload = first_payload.replace(
        b"https://news.example.test/story/1",
        b"https://news.example.test/story/2",
    ).replace(b"10:00:00", b"10:01:00")

    with Session(engine) as session:
        first = ingest_feed(
            session,
            _news_config(),
            first_payload,
            ingested_at_utc=first_ingested,
        )
        session.commit()
        second = ingest_feed(
            session,
            _news_config(),
            second_payload,
            ingested_at_utc=second_ingested,
        )
        session.commit()

        revisions = session.scalars(
            select(NewsArticleRevision).order_by(NewsArticleRevision.revision_no)
        ).all()
        assert first.inserted == 1
        assert second.inserted == 1
        assert second.unchanged == 0
        assert second.revisions == 1
        assert [row.revision_no for row in revisions] == [1, 2]
        assert revisions[0].content_hash != revisions[1].content_hash
        first_payload_data = json.loads(revisions[0].content_reference)
        second_payload_data = json.loads(revisions[1].content_reference)
        assert first_payload_data["title"] == second_payload_data["title"]
        assert first_payload_data["summary"] == second_payload_data["summary"]
        assert first_payload_data["url"] != second_payload_data["url"]
        assert first_payload_data["published_at_utc"] != second_payload_data["published_at_utc"]

    engine.dispose()


def test_agent_3_uses_stable_rss_guid_when_headline_changes() -> None:
    first_payload = _rss().replace(b"<link>https://news.example.test/story/1</link>", b"")
    revised_payload = first_payload.replace(
        b"Central bank statement", b"Revised central bank headline"
    )
    as_of = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)

    first = parse_feed(_news_config(), first_payload, ingested_at_utc=as_of)[0]
    revised = parse_feed(_news_config(), revised_payload, ingested_at_utc=as_of)[0]

    assert first.article_key == revised.article_key
    assert first.content_hash != revised.content_hash


def test_agent_3_preserves_external_https_article_links_without_fetching_them() -> None:
    payload = _rss().replace(
        b"https://news.example.test/story/1", b"https://publisher.example.com/story"
    )
    articles = parse_feed(
        _news_config(),
        payload,
        ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )
    assert articles[0].url == "https://publisher.example.com/story"


def test_agent_3_strips_whitespace_around_article_links() -> None:
    payload = _rss().replace(
        b"<link>https://news.example.test/story/1</link>",
        b"<link>\n  https://news.example.test/story/1  \n</link>",
    )
    article = parse_feed(
        _news_config(),
        payload,
        ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )[0]
    assert article.url == "https://news.example.test/story/1"


def test_agent_3_rejects_non_https_article_links() -> None:
    payload = _rss().replace(b"https://news.example.test/story/1", b"javascript:alert(1)")
    with pytest.raises(NewsFeedError, match="absolute HTTPS"):
        parse_feed(
            _news_config(),
            payload,
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
        )


def test_agent_3_persists_idempotently_and_tracks_content_revisions() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)
    with Session(engine) as session:
        first = ingest_feed(session, _news_config(), _rss(), ingested_at_utc=ingested)
        again = ingest_feed(session, _news_config(), _rss(), ingested_at_utc=ingested)
        revised = ingest_feed(
            session,
            _news_config(),
            _rss("Policy rate increased by 0.25 percentage points."),
            ingested_at_utc=ingested,
        )
        session.commit()
        revisions = session.scalars(
            select(NewsArticleRevision).order_by(NewsArticleRevision.revision_no)
        ).all()
        assert (first.inserted, first.unchanged) == (1, 0)
        assert (again.inserted, again.unchanged) == (0, 1)
        assert (revised.inserted, revised.revisions) == (1, 1)
        assert [row.revision_no for row in revisions] == [1, 2]
        sources = session.scalars(select(NewsSource)).all()
        assert len(sources) == 1
        assert sources[0].reliability_metadata["source_kind"] == "news"
        assert sources[0].reliability_metadata["reliability_calibration"] == "uncalibrated"
    engine.dispose()


def test_agent_4_validates_model_output_and_exact_evidence_spans() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "negative",
                "direction": "bearish",
                "impact_magnitude": "0.8",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "source_reliability": "0.9",
                "freshness": "1",
                "uncertainty": "0.2",
                "evidence_spans": ["rates remain unchanged"],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="local-test-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:123",
        title="Fed statement",
        text="The statement says rates remain unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )
    assert result.direction == "bearish"
    assert result.model_version == "local-test-v1"
    assert result.evidence_spans == ("rates remain unchanged",)


def test_agent_4_abstains_when_evidence_is_not_present_in_article() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "macro",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.1",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "unknown",
                "source_reliability": "0.5",
                "freshness": "1",
                "uncertainty": "0.8",
                "evidence_spans": ["fabricated quote"],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="local-test-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:123",
        title="Headline",
        text="Actual source text.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "evidence_validation_failed"
    assert result.direction == "unknown"
    assert result.uncertainty == 1
    assert result.evidence_spans == ()


def test_agent_4_abstains_when_model_supplies_no_evidence_spans() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "macro",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.1",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "unknown",
                "source_reliability": "0.5",
                "freshness": "1",
                "uncertainty": "0.8",
                "evidence_spans": [],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="local-test-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:no-evidence",
        title="Headline",
        text="Actual source text.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "evidence_validation_failed"
    assert result.direction == "unknown"
    assert result.evidence_spans == ()


def test_agent_4_abstains_on_schema_invalid_model_output() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "macro",
                "sentiment": "neutral",
                "direction": "not-a-valid-direction",
                "impact_magnitude": "0.1",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "unknown",
                "source_reliability": "0.5",
                "freshness": "1",
                "uncertainty": "0.8",
                "evidence_spans": [],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="local-test-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:invalid-schema",
        title="Headline",
        text="Actual source text.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "invalid_model_output"
    assert result.direction == "unknown"
    assert result.uncertainty == 1


def test_agent_4_abstains_when_local_model_provider_is_unavailable() -> None:
    from app.adapters.llm.openai_compatible import LocalModelError

    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            raise LocalModelError("local model offline")

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="local-test-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:offline",
        title="Headline",
        text="Actual source text.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "local_model_unavailable"
    assert result.direction == "unknown"
    assert result.evidence_spans == ()


def test_agent_4_analyzes_only_point_in_time_visible_news_and_persists_result() -> None:
    class Provider:
        calls = 0
        contexts: list[dict[str, object]] = []

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            self.contexts.append(dict(context or {}))
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.4",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "source_reliability": "0.9",
                "freshness": "1",
                "uncertainty": "0.3",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="local-test-v1")  # type: ignore[arg-type]
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)
    with Session(engine) as session:
        ingest_feed(session, _news_config(), _rss(), ingested_at_utc=as_of)
        source = session.scalar(select(NewsSource).where(NewsSource.source_key == "fixture"))
        assert source is not None
        session.add(
            NewsArticleRevision(
                article_key="fixture:future",
                revision_no=1,
                source_id=source.id,
                published_at_utc=datetime(2026, 12, 21, 11, 0, tzinfo=UTC),
                ingested_at_utc=datetime(2026, 12, 21, 11, 1, tzinfo=UTC),
                url="https://news.example.test/future",
                content_hash="f" * 64,
                status="active",
                content_reference='{"title":"Future","summary":"rates remain unchanged"}',
            )
        )
        session.commit()
        service = NewsIntelligenceService(session, analyzer)
        first = service.analyze_available(as_of_utc=as_of)
        second = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(first) == 1
        assert first[0].assessment.direction == "unknown"
        assert first[0].assessment.source_trust_basis == "unrated"
        assert first[0].assessment.source_reliability == Decimal("0.5")
        assert first[0].assessment.source_reliability_calibrated is False
        assert len(first[0].assessment.source_metadata_sha256) == 64
        assert provider.contexts[0]["provider"] == "Fixture Wire"
        assert provider.contexts[0]["source_key"] == "fixture"
        assert provider.contexts[0]["terms_reference"] == "https://news.example.test/terms"
        assert provider.contexts[0]["reliability_calibration"] == "uncalibrated"
        assert first[0].reused_existing is False
        assert len(second) == 1 and second[0].reused_existing is True
        assert provider.calls == 1
        assert len(session.scalars(select(NewsAssessment)).all()) == 1
        assert source.reliability_metadata["trust_basis"] == "unrated"
        source.reliability_metadata = {
            **source.reliability_metadata,
            "trust_basis": "primary_official",
        }
        session.flush()
        updated = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(updated) == 1 and updated[0].reused_existing is True
        assert updated[0].assessment.source_trust_basis == "unrated"
        assert provider.calls == 1
        assert len(session.scalars(select(NewsAssessment)).all()) == 1
        latest_reuse = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(latest_reuse) == 1 and latest_reuse[0].reused_existing is True
        assert latest_reuse[0].assessment.source_trust_basis == "unrated"
        assert provider.calls == 1
        assert len(session.scalars(select(NewsAssessment)).all()) == 1
    engine.dispose()


def test_agent_3_fetches_only_allowlisted_bounded_feed_and_persists() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    calls: list[tuple[str, float, int, tuple[str, ...]]] = []

    def fake_fetcher(url: str, timeout: float, max_bytes: int, hosts: tuple[str, ...]) -> bytes:
        calls.append((url, timeout, max_bytes, hosts))
        return _rss()

    with Session(engine) as session:
        report = collect_feed(
            session,
            _news_config(),
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
            fetcher=fake_fetcher,
        )
        session.commit()
        assert report.inserted == 1
        assert len(calls) == 1
        assert calls[0][0] == "https://news.example.test/rss.xml"
        assert calls[0][3] == ("news.example.test",)
    engine.dispose()


def test_agent_3_rejects_oversized_feed_before_parsing() -> None:
    from app.agents.agent_03_news_collector.service import fetch_feed_payload

    with pytest.raises(ValueError, match="size limit"):
        fetch_feed_payload(
            _news_config(),
            max_bytes=8,
            fetcher=lambda url, timeout, limit, hosts: b"x" * 9,
        )


def test_agent_3_rejects_feed_url_credentials_before_fetch() -> None:
    from app.agents.agent_03_news_collector.service import fetch_feed_payload

    config = NewsSourceConfig(
        source_key="credentialed",
        provider="Credentialed",
        feed_url="https://user:secret@news.example.test/rss.xml",
        allowed_hosts=("news.example.test",),
        terms_reference="https://news.example.test/terms",
    )
    called = False

    def forbidden_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal called
        called = True
        return _rss()

    with pytest.raises(ValueError, match="credential-free"):
        fetch_feed_payload(config, fetcher=forbidden_fetcher)
    assert called is False


def test_agent_3_rejects_xml_dtd_and_entity_declarations() -> None:
    from app.agents.agent_03_news_collector.rss import NewsFeedError, parse_feed

    payload = b'<!DOCTYPE rss [<!ENTITY x "expanded">]><rss><channel></channel></rss>'
    with pytest.raises(NewsFeedError, match="DTD"):
        parse_feed(_news_config(), payload)


def test_agent_3_enforces_parse_size_and_entry_limits() -> None:
    from app.agents.agent_03_news_collector.rss import NewsFeedError, parse_feed

    with pytest.raises(NewsFeedError, match="size limit"):
        parse_feed(_news_config(), _rss(), max_payload_bytes=8)

    repeated_items = _rss().replace(
        b"</channel>",
        b"<item><title>Second</title><link>https://news.example.test/2</link>"
        b"<guid>fixture-2</guid><pubDate>2026-12-21T10:00:00+00:00</pubDate></item></channel>",
    )
    with pytest.raises(NewsFeedError, match="article count"):
        parse_feed(_news_config(), repeated_items, max_articles=1)


def test_agent_3_does_not_expose_fetcher_exception_details() -> None:
    from urllib.error import URLError

    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    def leaking_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        raise URLError("token=super-secret-value")

    with Session(engine) as session:
        batch = NewsCollectorRunner(session, NewsSourceRegistry((_news_config(),))).collect_all(
            fetcher=leaking_fetcher,
            retry_attempts=0,
        )
        assert batch.failed == 1
        assert "super-secret-value" not in batch.errors[0].message
        assert batch.errors[0].message == "temporary feed transport failure"
    engine.dispose()


def test_agent_3_does_not_fetch_unallowlisted_feed_host() -> None:
    from app.agents.agent_03_news_collector.service import fetch_feed_payload

    config = NewsSourceConfig(
        source_key="bad",
        provider="Bad",
        feed_url="https://evil.example.test/rss.xml",
        allowed_hosts=("news.example.test",),
        terms_reference="https://news.example.test/terms",
    )
    called = False

    def forbidden_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal called
        called = True
        return b""

    with pytest.raises(ValueError, match="allowlisted"):
        fetch_feed_payload(config, fetcher=forbidden_fetcher)
    assert called is False


def test_agent_3_loads_approved_sources_and_keeps_forex_factory_manual_only() -> None:
    from pathlib import Path

    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry

    registry = NewsSourceRegistry.from_toml(
        Path(__file__).parents[1] / "config" / "news_sources.toml"
    )
    assert len(registry.enabled_sources) == 7
    forex_factory = registry.get("forex_factory_calendar")
    assert forex_factory.enabled is False
    assert forex_factory.access_mode == "manual_reference_only"
    assert forex_factory.feed_url == ""


def test_agent_3_runner_isolates_feed_failures_and_continues() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    good = _news_config()
    bad = NewsSourceConfig(
        source_key="temporary_failure",
        provider="Temporary Failure",
        feed_url="https://bad.example.test/rss.xml",
        allowed_hosts=("bad.example.test",),
        terms_reference="https://bad.example.test/terms",
    )

    def fake_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        if "bad.example.test" in url:
            raise ValueError("temporary source outage")
        return _rss()

    with Session(engine) as session:
        batch = NewsCollectorRunner(session, NewsSourceRegistry((good, bad))).collect_all(
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
            fetcher=fake_fetcher,
        )
        session.commit()
        assert (batch.attempted, batch.succeeded, batch.failed) == (2, 1, 1)
        assert batch.reports[0].inserted == 1
        assert batch.errors[0].source_key == "temporary_failure"
        assert len(session.scalars(select(NewsSource)).all()) == 1
    engine.dispose()


def test_agent_3_refuses_automated_fetch_for_manual_only_source() -> None:
    from app.agents.agent_03_news_collector.service import fetch_feed_payload

    manual = NewsSourceConfig(
        source_key="manual_calendar",
        provider="Manual Calendar",
        feed_url="",
        allowed_hosts=("calendar.example.test",),
        terms_reference="https://calendar.example.test/terms",
        enabled=False,
        access_mode="manual_reference_only",
        source_kind="economic_calendar",
    )
    called = False

    def forbidden_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal called
        called = True
        return b""

    with pytest.raises(ValueError, match="disabled"):
        fetch_feed_payload(manual, fetcher=forbidden_fetcher)
    assert called is False


def test_agent_3_runner_retries_transient_transport_failures_with_bounded_backoff() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    calls = 0
    delays: list[float] = []

    def flaky_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise TimeoutError("temporary network timeout")
        return _rss()

    with Session(engine) as session:
        batch = NewsCollectorRunner(session, NewsSourceRegistry((_news_config(),))).collect_all(
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
            fetcher=flaky_fetcher,
            retry_attempts=2,
            retry_backoff_seconds=0.25,
            sleep_fn=delays.append,
        )
        session.commit()

        assert (batch.attempted, batch.succeeded, batch.failed) == (1, 1, 0)
        assert calls == 3
        assert delays == [0.25, 0.5]
        assert len(session.scalars(select(NewsArticleRevision)).all()) == 1

    engine.dispose()


def test_agent_3_runner_enforces_per_host_minimum_request_interval() -> None:
    from dataclasses import replace

    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    first_source = replace(
        _news_config(),
        source_key="fixture_first",
        min_interval_seconds=1.0,
    )
    second_source = replace(
        _news_config(),
        source_key="fixture_second",
        min_interval_seconds=1.0,
    )
    clock = [0.0]
    delays: list[float] = []
    calls = 0

    def monotonic() -> float:
        return clock[0]

    def sleep(delay: float) -> None:
        delays.append(delay)
        clock[0] += delay

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal calls
        calls += 1
        return _rss()

    with Session(engine) as session:
        batch = NewsCollectorRunner(
            session,
            NewsSourceRegistry((first_source, second_source)),
        ).collect_all(
            fetcher=fetcher,
            retry_attempts=0,
            sleep_fn=sleep,
            monotonic_fn=monotonic,
        )
        session.commit()
        assert (batch.attempted, batch.succeeded, batch.failed) == (2, 2, 0)
        assert calls == 2
        assert delays == [1.0]

    engine.dispose()


def test_agent_03_runner_audits_caller_commit_and_exposes_source_health() -> None:
    from app.agents.agent_03_news_collector.health import load_news_source_health
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    with Session(caller_engine) as session:
        batch = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        ).collect_all(
            fetcher=lambda url, timeout, limit, hosts: _rss(),
            retry_attempts=0,
        )
        assert batch.run_id
        with audit_factory() as audit_session:
            before_commit = audit_session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == batch.run_id)
                .order_by(AuditEvent.id)
            ).all()
            assert [row.event_type for row in before_commit] == [
                "news.feed.started",
                "news.feed.staged",
            ]
            assert "feed_url" not in before_commit[0].payload
            pending_health = load_news_source_health(audit_session)
            assert pending_health[0].status == "in_progress"

        session.commit()

    with audit_factory() as audit_session:
        committed = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == batch.run_id)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in committed] == [
            "news.feed.started",
            "news.feed.staged",
            "news.feed.committed",
        ]
        health = load_news_source_health(audit_session)
        assert health[0].source_key == "fixture"
        assert health[0].status == "healthy"
        assert health[0].last_attempted_at_utc is not None
        assert health[0].last_success_at_utc is not None
        assert health[0].consecutive_failures == 0

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_runner_audits_caller_rollback() -> None:
    from app.agents.agent_03_news_collector.health import load_news_source_health
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    with Session(caller_engine) as session:
        batch = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        ).collect_all(
            fetcher=lambda url, timeout, limit, hosts: _rss(),
            retry_attempts=0,
        )
        session.rollback()

    with audit_factory() as audit_session:
        events = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == batch.run_id)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.staged",
            "news.feed.rolled_back",
        ]
        health = load_news_source_health(audit_session)
        assert health[0].status == "rolled_back"
        assert health[0].last_success_at_utc is None

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_failed_feed_is_audited_without_exception_details() -> None:
    from urllib.error import URLError

    from app.agents.agent_03_news_collector.health import load_news_source_health
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    def failed_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        raise URLError("api_token=do-not-persist-this-value")

    with Session(caller_engine) as session:
        batch = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        ).collect_all(fetcher=failed_fetcher, retry_attempts=0)
        assert batch.failed == 1
        assert batch.errors[0].message == "temporary feed transport failure"

    with audit_factory() as audit_session:
        events = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == batch.run_id)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.failed",
        ]
        assert all("do-not-persist-this-value" not in str(row.payload) for row in events)
        health = load_news_source_health(audit_session)
        assert health[0].status == "degraded"
        assert health[0].last_error_type == "TransientNewsFeedError"
        assert health[0].consecutive_failures == 1

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_audit_start_failure_prevents_network_fetch() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    called = False

    def unavailable_audit_factory() -> Session:
        raise RuntimeError("audit storage unavailable")

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal called
        called = True
        return _rss()

    with Session(engine) as session:
        runner = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=unavailable_audit_factory,
        )
        with pytest.raises(RuntimeError, match="audit storage unavailable"):
            runner.collect_all(fetcher=fetcher, retry_attempts=0)
        assert called is False

    engine.dispose()


def test_agent_3_runner_respects_retry_after_header_delay() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.agents.agent_03_news_collector.service import TransientNewsFeedError

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    calls = 0
    delays: list[float] = []

    def retry_after_fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TransientNewsFeedError(
                "temporary failure",
                retry_after_seconds=2.5,
            )
        return _rss()

    with Session(engine) as session:
        batch = NewsCollectorRunner(session, NewsSourceRegistry((_news_config(),))).collect_all(
            fetcher=retry_after_fetcher,
            retry_attempts=1,
            retry_backoff_seconds=0.25,
            sleep_fn=delays.append,
        )
        session.commit()
        assert (batch.attempted, batch.succeeded, batch.failed) == (1, 1, 0)
        assert calls == 2
        assert delays == [2.5]

    engine.dispose()


def test_agent_3_runner_does_not_retry_invalid_feed_payloads() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    calls = 0

    def invalid_feed(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal calls
        calls += 1
        return b"not valid XML"

    with Session(engine) as session:
        batch = NewsCollectorRunner(session, NewsSourceRegistry((_news_config(),))).collect_all(
            fetcher=invalid_feed,
            retry_attempts=4,
            sleep_fn=lambda delay: pytest.fail("invalid feed must not be retried"),
        )
        assert (batch.attempted, batch.succeeded, batch.failed) == (1, 0, 1)
        assert calls == 1
        assert batch.errors[0].error_type == "NewsFeedError"

    engine.dispose()


def test_agent_1_fetches_all_pairs_before_persisting_any_history(monkeypatch, caplog) -> None:
    import logging

    import app.agents.agent_01_market_data.collector as collector_module
    from app.services.mt5_data_bridge import HistoryIngestionReport

    caplog.set_level(logging.INFO, logger=collector_module.__name__)
    events: list[tuple[str, str, Timeframe]] = []
    sentinel = HistoryIngestionReport(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        requested_max_bars=1234,
        terminal_max_bars=None,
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
    metadata = object()
    batch = object()

    def fake_fetch(
        client: object,
        symbol: str,
        timeframe: Timeframe,
        *,
        max_bars: int,
    ) -> tuple[object, object]:
        assert max_bars == 1234
        events.append(("fetch", symbol, timeframe))
        return metadata, batch

    def fake_persist(
        session: Session,
        symbol: str,
        timeframe: Timeframe,
        fetched_metadata: object,
        fetched_batch: object,
    ) -> HistoryIngestionReport:
        assert fetched_metadata is metadata
        assert fetched_batch is batch
        events.append(("persist", symbol, timeframe))
        return sentinel

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    monkeypatch.setattr(collector_module, "persist_history_batch", fake_persist)
    collector = MarketDataCollector(client=object())  # type: ignore[arg-type]
    engine = create_engine("sqlite://")
    with Session(engine) as session:
        reports = collector.collect(
            session,
            symbols=("EURUSD", "XAUUSD"),
            timeframes=(Timeframe.M5, Timeframe.H1),
            max_bars=1234,
        )
    engine.dispose()

    expected_pairs = [
        ("EURUSD", Timeframe.M5),
        ("EURUSD", Timeframe.H1),
        ("XAUUSD", Timeframe.M5),
        ("XAUUSD", Timeframe.H1),
    ]
    assert events == [
        *(("fetch", symbol, timeframe) for symbol, timeframe in expected_pairs),
        *(("persist", symbol, timeframe) for symbol, timeframe in expected_pairs),
    ]
    assert len(reports) == 4
    run_ids = {report.collection_run_id for report in reports}
    assert len(run_ids) == 1
    run_id = next(iter(run_ids))
    assert run_id is not None
    assert all(report.collection_started_at_utc is not None for report in reports)
    assert all(report.collection_finished_at_utc is not None for report in reports)
    assert all(report.collection_duration_ms is not None for report in reports)

    start_event = next(
        record
        for record in caplog.records
        if getattr(record, "event", None) == "market_data_collection_started"
    )
    complete_event = next(
        record
        for record in caplog.records
        if getattr(record, "event", None) == "market_data_collection_staged"
    )
    assert start_event.collection_run_id == run_id
    assert complete_event.collection_run_id == run_id
    assert complete_event.inserted_bars == 0
    assert complete_event.pair_count == 4


@pytest.mark.parametrize(
    ("symbols", "timeframes", "max_bars", "message"),
    [
        (("EURUSD", "EURUSD"), (Timeframe.M5,), 100, "symbols must be unique"),
        (("EURUSD",), (Timeframe.M5, Timeframe.M5), 100, "timeframes must be unique"),
        ((" ",), (Timeframe.M5,), 100, "empty values"),
        (("EURUSD",), (Timeframe.M5,), 0, "max_bars"),
        (("EURUSD",), (Timeframe.M5,), 2_000_001, "max_bars"),
    ],
)
def test_agent_1_rejects_invalid_collection_configuration(
    symbols: tuple[str, ...],
    timeframes: tuple[Timeframe, ...],
    max_bars: int,
    message: str,
) -> None:
    collector = MarketDataCollector(client=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match=message):
        collector.collect(
            object(),  # type: ignore[arg-type]
            symbols=symbols,
            timeframes=timeframes,
            max_bars=max_bars,
        )


def test_agent_2_persists_idempotent_point_in_time_features_and_excludes_late_revision() -> None:
    from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
    from app.data.models import DatasetSnapshot, FeatureSet, MarketRecord

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    start = datetime(2026, 12, 1, tzinfo=UTC)
    as_of = start + timedelta(minutes=60 * 5)

    with Session(engine) as session:
        records = []
        for index in range(60):
            opened = start + timedelta(minutes=5 * index)
            base = Decimal(100 + index)
            records.append(
                MarketRecord(
                    record_key=f"fixture:EURUSD:M5:{opened.isoformat()}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe="M5",
                    event_time_utc=opened,
                    available_at_utc=opened + timedelta(minutes=5),
                    open=base,
                    high=base + Decimal(2),
                    low=base - Decimal(1),
                    close=base + Decimal(1),
                    source="fixture",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                )
            )

        last_open = start + timedelta(minutes=5 * 59)
        records.append(
            MarketRecord(
                record_key=f"fixture:EURUSD:M5:{last_open.isoformat()}",
                revision_no=2,
                record_kind="bar",
                instrument="EURUSD",
                timeframe="M5",
                event_time_utc=last_open,
                available_at_utc=as_of + timedelta(minutes=1),
                open=Decimal(159),
                high=Decimal(161),
                low=Decimal(158),
                close=Decimal("160.5"),
                source="fixture",
                quality_flags=[],
                source_metadata={
                    "bar_status": "closed",
                    "revision_reason": "late_broker_correction",
                },
            )
        )
        session.add_all(records)
        session.commit()

        service = QuantAnalysisService(session)
        first = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        repeated = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        session.commit()

        assert first.features.sample_size == 60
        assert first.features.values["last_close"] == Decimal("160")
        assert repeated.snapshot_id == first.snapshot_id
        assert repeated.feature_set_id == first.feature_set_id
        assert len(session.scalars(select(DatasetSnapshot)).all()) == 1
        assert len(session.scalars(select(FeatureSet)).all()) == 1

        after_revision = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of + timedelta(minutes=2),
        )
        session.commit()

        assert after_revision.features.sample_size == 60
        assert after_revision.features.values["last_close"] == Decimal("160.5")
        assert after_revision.snapshot_id != first.snapshot_id
        assert after_revision.feature_set_id != first.feature_set_id
        assert len(session.scalars(select(DatasetSnapshot)).all()) == 2
        assert len(session.scalars(select(FeatureSet)).all()) == 2

    engine.dispose()


def test_agent_3_to_agent_4_persists_and_reuses_explicit_no_llm_abstention() -> None:
    from app.agents.agent_04_news_intelligence.factory import build_news_intelligence_analyzer

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)
    analyzer = build_news_intelligence_analyzer({"LOCAL_LLM_ENABLED": "false"})

    with Session(engine) as session:
        ingestion = ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        assert ingestion.inserted == 1

        service = NewsIntelligenceService(session, analyzer)
        first = service.analyze_available(as_of_utc=ingested_at)
        session.commit()
        second = service.analyze_available(as_of_utc=ingested_at)
        session.commit()

        assert len(first) == 1
        assert first[0].assessment.analysis_status == "abstained"
        assert first[0].assessment.abstention_reason == "llm_disabled"
        assert first[0].assessment.direction == "unknown"
        assert first[0].assessment.sentiment == "uncertain"
        assert first[0].assessment.uncertainty == 1
        assert first[0].assessment.evidence_spans == ()
        assert first[0].assessment.model_version == "no-llm-abstain-v1"
        assert first[0].reused_existing is False
        assert len(second) == 1
        assert second[0].reused_existing is True
        assert second[0].assessment == first[0].assessment
        assert len(session.scalars(select(NewsAssessment)).all()) == 1

    engine.dispose()


def test_agent_1_ingestion_flows_into_agent_2_point_in_time_analysis() -> None:
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch, Mt5Bar
    from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
    from app.data.models import DatasetSnapshot, FeatureSet, Instrument, MarketRecord

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    start = datetime(2026, 12, 1, tzinfo=UTC)
    timeframe = Timeframe.M5
    bars = tuple(
        Mt5Bar(
            instrument="EURUSD",
            timeframe=timeframe,
            open_time_utc=start + timedelta(minutes=5 * index),
            available_at_utc=start + timedelta(minutes=5 * (index + 1)),
            open=Decimal(100 + index),
            high=Decimal(102 + index),
            low=Decimal(99 + index),
            close=Decimal(101 + index),
            tick_volume=100 + index,
            spread_points=12,
            real_volume=Decimal(0),
            quality_flags=(),
        )
        for index in range(60)
    )
    batch = HistoryBatch(
        instrument="EURUSD",
        timeframe=timeframe,
        bars=bars,
        requested_max_bars=100,
        terminal_max_bars=1000,
        limit_reached=False,
    )
    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
        description="Euro vs US Dollar",
        base_currency="EUR",
        profit_currency="USD",
        margin_currency="USD",
        contract_size=Decimal("100000"),
        point=Decimal("0.00001"),
        digits=5,
        tick_size=Decimal("0.00001"),
        tick_value=Decimal("1"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        stops_level_points=0,
        freeze_level_points=0,
        trade_mode=0,
    )

    class ReadOnlyFixtureClient:
        def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
            assert symbol == "EURUSD"
            return metadata

        def available_history(
            self,
            symbol: str,
            requested_timeframe: Timeframe,
            *,
            max_bars: int,
        ) -> HistoryBatch:
            assert symbol == "EURUSD"
            assert requested_timeframe is timeframe
            assert max_bars == 100
            return batch

    as_of = start + timedelta(minutes=5 * 60)
    with Session(engine) as session:
        ingestion_reports = MarketDataCollector(ReadOnlyFixtureClient()).collect(
            session,
            symbols=("EURUSD",),
            timeframes=(timeframe,),
            max_bars=100,
        )
        session.commit()

        assert len(ingestion_reports) == 1
        assert ingestion_reports[0].inserted_bars == 60
        assert session.scalar(select(Instrument).where(Instrument.internal_symbol == "EURUSD"))
        assert len(session.scalars(select(MarketRecord)).all()) == 60

        analysis = QuantAnalysisService(session).analyze_and_persist(
            instrument="EURUSD",
            timeframe=timeframe,
            as_of_utc=as_of,
        )
        session.commit()

        assert analysis.features.sample_size == 60
        assert analysis.features.values["last_close"] == Decimal("160")
        assert len(session.scalars(select(DatasetSnapshot)).all()) == 1
        assert len(session.scalars(select(FeatureSet)).all()) == 1

    engine.dispose()


def test_agent_3_to_agent_4_uses_immutable_source_metadata_per_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from dataclasses import replace
    from typing import Any

    from app.agents.agent_04_news_intelligence.factory import build_news_intelligence_analyzer
    from sqlalchemy import event
    from sqlalchemy.orm import ORMExecuteState

    calls = 0

    def fake_urlopen(request: Any, timeout: float) -> Any:
        nonlocal calls
        calls += 1
        assert request.full_url == "http://127.0.0.1:8888/v1/chat/completions"
        assert timeout == 60
        request_payload = json.loads(request.data.decode("utf-8"))
        assert request_payload["temperature"] == 0
        assert request_payload["response_format"] == {"type": "json_object"}
        model_result = {
            "entities": ["Central Bank"],
            "instruments": ["EURUSD"],
            "event_category": "central_bank",
            "sentiment": "neutral",
            "direction": "unknown",
            "impact_magnitude": "0.35",
            "relevance": "0.8",
            "materiality": "0.6",
            "expected_horizon": "intraday",
            "source_reliability": "0.99",
            "freshness": "0.9",
            "uncertainty": "0.25",
            "evidence_spans": ["Policy rate remains unchanged."],
        }
        from unittest.mock import MagicMock

        envelope = {"choices": [{"message": {"content": json.dumps(model_result)}}]}
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(envelope).encode("utf-8")
        return response

    monkeypatch.setattr("app.adapters.llm.openai_compatible.urlopen", fake_urlopen)
    analyzer = build_news_intelligence_analyzer(
        {
            "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
            "LOCAL_LLM_MODEL": "fixture-local-model",
        }
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)
    revised_at = ingested_at + timedelta(minutes=5)

    with Session(engine) as session:
        ingestion = ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        assert ingestion.inserted == 1

        lock_observed = False

        def observe_statement(state: ORMExecuteState) -> None:
            nonlocal lock_observed
            if getattr(state.statement, "_for_update_arg", None) is not None:
                lock_observed = True

        event.listen(session, "do_orm_execute", observe_statement)
        service = NewsIntelligenceService(session, analyzer)
        first = service.analyze_available(as_of_utc=ingested_at)
        session.commit()
        assert lock_observed is True
        event.remove(session, "do_orm_execute", observe_statement)
        cached = service.analyze_available(as_of_utc=ingested_at)
        session.commit()

        assert len(first) == 1
        assert first[0].assessment.analysis_status == "analyzed"
        assert first[0].assessment.direction == "unknown"
        assert first[0].assessment.evidence_spans == ("Policy rate remains unchanged.",)
        assert first[0].assessment.model_version == "fixture-local-model"
        assert first[0].assessment.source_reliability == Decimal("0.5")
        assert first[0].assessment.source_reliability_calibrated is False
        assert first[0].assessment.source_trust_basis == "unrated"
        assert first[0].reused_existing is False
        assert len(cached) == 1
        assert cached[0].reused_existing is True
        assert cached[0].assessment == first[0].assessment
        assert calls == 1

        source = session.scalar(select(NewsSource).where(NewsSource.source_key == "fixture"))
        assert source is not None
        source.reliability_metadata = {
            **source.reliability_metadata,
            "trust_basis": "primary_official",
        }
        session.commit()

        # Mutating the current source row cannot rewrite the provenance already
        # frozen into revision 1, so its assessment remains cacheable.
        refreshed = service.analyze_available(as_of_utc=ingested_at)
        session.commit()
        assert len(refreshed) == 1
        assert refreshed[0].reused_existing is True
        assert refreshed[0].assessment.source_trust_basis == "unrated"
        assert calls == 1

        updated_config = replace(
            _news_config(),
            trust_basis="primary_official",
            terms_reference="https://news.example.test/terms/primary",
        )
        revised_ingestion = ingest_feed(
            session,
            updated_config,
            _rss(),
            ingested_at_utc=revised_at,
        )
        session.commit()
        assert revised_ingestion.inserted == 1
        assert revised_ingestion.revisions == 1

        revised = service.analyze_available(as_of_utc=revised_at)
        session.commit()
        assessments = session.scalars(select(NewsAssessment).order_by(NewsAssessment.id)).all()
        revisions = session.scalars(
            select(NewsArticleRevision).order_by(NewsArticleRevision.revision_no)
        ).all()
        assert len(revised) == 1
        assert revised[0].assessment.source_trust_basis == "primary_official"
        assert revised[0].reused_existing is False
        assert len(revisions) == 2
        assert len(assessments) == 2
        assert calls == 2

        original_payload = json.loads(revisions[0].content_reference)
        revised_payload = json.loads(revisions[1].content_reference)
        assert original_payload["source_context"]["trust_basis"] == "unrated"
        assert revised_payload["source_context"]["trust_basis"] == "primary_official"

    engine.dispose()


def test_agent_4_assessment_rollback_is_retried_after_process_restart() -> None:
    class Provider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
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
                "source_reliability": "0.99",
                "freshness": "0.9",
                "uncertainty": "0.3",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="rollback-test-v1")  # type: ignore[arg-type]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)

    with Session(engine) as setup_session:
        ingestion = ingest_feed(
            setup_session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        setup_session.commit()
        assert ingestion.inserted == 1

    # Simulate a worker that successfully calls the provider but crashes before
    # its database transaction commits the assessment.
    with Session(engine) as interrupted_session:
        interrupted = NewsIntelligenceService(interrupted_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        assert len(interrupted) == 1
        assert interrupted[0].reused_existing is False
        assert provider.calls == 1
        interrupted_session.rollback()

    # A fresh worker/session must not mistake the rolled-back result for a cache hit.
    with Session(engine) as restarted_session:
        recovered = NewsIntelligenceService(restarted_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        assert len(recovered) == 1
        assert recovered[0].reused_existing is False
        assert recovered[0].assessment.analysis_status == "analyzed"
        assert recovered[0].assessment.evidence_spans == ("Policy rate remains unchanged.",)
        assert provider.calls == 2
        restarted_session.commit()

    # Once committed, a later restart must reuse the durable assessment.
    with Session(engine) as verification_session:
        cached = NewsIntelligenceService(verification_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        assert len(cached) == 1
        assert cached[0].reused_existing is True
        assert provider.calls == 2
        assert len(verification_session.scalars(select(NewsAssessment)).all()) == 1

    engine.dispose()


def test_agent_1_persistence_failure_rolls_back_all_pair_writes(monkeypatch, caplog) -> None:
    import logging
    from dataclasses import replace
    from typing import cast

    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import (
        BrokerSymbolMetadata,
        HistoryBatch,
        Mt5ReadOnlyClient,
    )
    from app.services.mt5_data_bridge import (
        HistoryIngestionReport,
        persist_history_batch,
    )

    caplog.set_level(logging.INFO, logger=collector_module.__name__)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    original_metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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
    metadata_by_symbol = {
        "EURUSD": original_metadata,
        "GBPUSD": replace(original_metadata, symbol="GBPUSD"),
    }
    batch_by_symbol = {
        symbol: HistoryBatch(
            instrument=symbol,
            timeframe=Timeframe.M5,
            bars=(),
            requested_max_bars=10,
            terminal_max_bars=1000,
            limit_reached=False,
        )
        for symbol in ("EURUSD", "GBPUSD")
    }

    def fake_fetch(
        client: Mt5ReadOnlyClient,
        symbol: str,
        timeframe: Timeframe,
        *,
        max_bars: int,
    ) -> tuple[BrokerSymbolMetadata, HistoryBatch]:
        assert max_bars == 10
        return metadata_by_symbol[symbol], batch_by_symbol[symbol]

    real_persist = persist_history_batch

    def fail_second_persist(
        session: Session,
        symbol: str,
        timeframe: Timeframe,
        metadata: BrokerSymbolMetadata,
        batch: HistoryBatch,
    ) -> HistoryIngestionReport:
        if symbol == "EURUSD":
            return real_persist(session, symbol, timeframe, metadata, batch)
        raise RuntimeError("simulated second-pair persistence failure")

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    monkeypatch.setattr(collector_module, "persist_history_batch", fail_second_persist)

    with Session(engine) as session:
        with pytest.raises(RuntimeError, match="second-pair"):
            MarketDataCollector(client=cast(Mt5ReadOnlyClient, object())).collect(
                session,
                symbols=("EURUSD", "GBPUSD"),
                timeframes=(Timeframe.M5,),
                max_bars=10,
            )

        failure_event = next(
            record
            for record in caplog.records
            if getattr(record, "event", None) == "market_data_collection_failed"
            and getattr(record, "phase", None) == "persist"
        )
        assert failure_event.persisted_pairs_before_failure == 1
        assert session.in_transaction()
        assert len(session.scalars(select(Instrument)).all()) == 0
        assert len(session.scalars(select(InstrumentContractRevision)).all()) == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 0
        session.commit()
        assert len(session.scalars(select(Instrument)).all()) == 0

    engine.dispose()


def test_agent_1_fetch_failure_prevents_partial_database_persistence(caplog) -> None:
    import logging

    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch

    caplog.set_level(logging.INFO, logger=collector_module.__name__)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    calls: list[str] = []

    class FailingReadOnlyClient:
        def symbol_metadata(self, symbol: str) -> BrokerSymbolMetadata:
            calls.append(f"metadata:{symbol}")
            if symbol == "GBPUSD":
                raise RuntimeError("broker metadata request failed")
            return BrokerSymbolMetadata(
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

        def available_history(
            self,
            symbol: str,
            timeframe: Timeframe,
            *,
            max_bars: int,
        ) -> HistoryBatch:
            calls.append(f"history:{symbol}:{timeframe.value}")
            return HistoryBatch(
                instrument=symbol,
                timeframe=timeframe,
                bars=(),
                requested_max_bars=max_bars,
                terminal_max_bars=None,
                limit_reached=False,
            )

    with Session(engine) as session:
        with pytest.raises(RuntimeError, match="broker metadata request failed"):
            MarketDataCollector(FailingReadOnlyClient()).collect(
                session,
                symbols=("EURUSD", "GBPUSD"),
                timeframes=(Timeframe.M5,),
                max_bars=100,
            )

        assert calls == [
            "metadata:EURUSD",
            "history:EURUSD:M5",
            "metadata:GBPUSD",
        ]
        assert session.scalar(select(NewsAssessment).limit(1)) is None
        from app.data.models import Instrument, MarketRecord

        assert session.scalar(select(Instrument).limit(1)) is None
        assert session.scalar(select(MarketRecord).limit(1)) is None

    failure_event = next(
        record
        for record in caplog.records
        if getattr(record, "event", None) == "market_data_collection_failed"
    )
    assert failure_event.phase == "fetch"
    assert failure_event.completed_fetch_pairs == 1
    assert failure_event.collection_run_id
    engine.dispose()


def test_agent_4_rejects_persisted_article_content_hash_mismatch() -> None:
    import json

    analyzer = NewsIntelligenceAnalyzer(None, model_version="hash-check-no-llm-v1")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)

    with Session(engine) as session:
        ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        revision = session.scalar(select(NewsArticleRevision))
        assert revision is not None and revision.content_reference is not None
        corrupted = json.loads(revision.content_reference)
        corrupted["summary"] = "tampered article text"
        revision.content_reference = json.dumps(corrupted, sort_keys=True)
        session.commit()

        with pytest.raises(ValueError, match="content hash does not match"):
            NewsIntelligenceService(session, analyzer).analyze_available(as_of_utc=ingested_at)
        assert len(session.scalars(select(NewsAssessment)).all()) == 0

    engine.dispose()


def test_agent_4_rechecks_content_integrity_before_reusing_cached_assessment() -> None:
    import json

    class Provider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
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
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="cached-integrity-v1")  # type: ignore[arg-type]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)

    with Session(engine) as session:
        ingest_feed(session, _news_config(), _rss(), ingested_at_utc=ingested_at)
        session.commit()
        first = NewsIntelligenceService(session, analyzer).analyze_available(as_of_utc=ingested_at)
        session.commit()
        assert len(first) == 1
        assert first[0].reused_existing is False
        assert provider.calls == 1

        revision = session.scalar(select(NewsArticleRevision))
        assert revision is not None and revision.content_reference is not None
        corrupted = json.loads(revision.content_reference)
        corrupted["summary"] = "tampered after assessment creation"
        revision.content_reference = json.dumps(corrupted, sort_keys=True)
        session.commit()

        with pytest.raises(ValueError, match="content hash does not match"):
            NewsIntelligenceService(session, analyzer).analyze_available(as_of_utc=ingested_at)
        assert provider.calls == 1
        assert len(session.scalars(select(NewsAssessment)).all()) == 1

    engine.dispose()


def test_agent_4_retries_transient_model_unavailability_instead_of_caching_abstention() -> None:
    from app.adapters.llm.openai_compatible import LocalModelError

    class RecoveringProvider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            if self.calls == 1:
                raise LocalModelError("local model temporarily unavailable")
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
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    provider = RecoveringProvider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="retry-model-v1")  # type: ignore[arg-type]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)

    with Session(engine) as setup:
        ingest_feed(setup, _news_config(), _rss(), ingested_at_utc=ingested_at)
        setup.commit()

    with Session(engine) as first_session:
        first = NewsIntelligenceService(first_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        first_session.commit()
        assert len(first) == 1
        assert first[0].assessment.analysis_status == "abstained"
        assert first[0].assessment.abstention_reason == "local_model_unavailable"
        assert first[0].reused_existing is False

    with Session(engine) as recovered_session:
        recovered = NewsIntelligenceService(recovered_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        recovered_session.commit()
        assert len(recovered) == 1
        assert recovered[0].assessment.analysis_status == "analyzed"
        assert recovered[0].reused_existing is False
        assert provider.calls == 2

    with Session(engine) as cached_session:
        cached = NewsIntelligenceService(cached_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        cached_session.commit()
        assert len(cached) == 1
        assert cached[0].assessment.analysis_status == "analyzed"
        assert cached[0].reused_existing is True
        assert provider.calls == 2
        assert len(cached_session.scalars(select(NewsAssessment)).all()) == 2

    engine.dispose()


def test_agent_3_concurrent_distinct_revision_is_not_misclassified_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from app.agents.agent_03_news_collector.service import persist_articles
    from app.data.repositories import DuplicateRecord, NewsRepository
    from app.domain.contracts import NewsArticleContentV2

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 24, 10, 5, tzinfo=UTC)
    original_append = NewsRepository.append_revision
    competing_inserted = False

    with Session(engine) as session:
        initial = ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        assert initial.inserted == 1
        source = session.scalar(select(NewsSource))
        assert source is not None
        corrected_articles = parse_feed(
            _news_config(),
            _rss("Policy rate increased by 0.25 percentage points."),
            ingested_at_utc=ingested_at,
        )

        def append_with_competing_revision(
            repository: NewsRepository, article: NewsArticleRevision
        ) -> NewsArticleRevision:
            nonlocal competing_inserted
            if not competing_inserted:
                competing_inserted = True
                competing_summary = "Concurrent correction from another worker."
                competing_content = NewsArticleContentV2(
                    article_key=corrected_articles[0].article_key,
                    revision_no=2,
                    title=corrected_articles[0].title,
                    summary=competing_summary,
                    url=corrected_articles[0].url,
                    language=corrected_articles[0].language,
                    published_at_utc=corrected_articles[0].published_at_utc,
                    source_context=corrected_articles[0].source_context,
                )
                competing_hash = competing_content.content_sha256
                competing = NewsArticleRevision(
                    article_key=corrected_articles[0].article_key,
                    revision_no=2,
                    source_id=source.id,
                    published_at_utc=corrected_articles[0].published_at_utc,
                    ingested_at_utc=corrected_articles[0].ingested_at_utc,
                    corrected_at_utc=corrected_articles[0].ingested_at_utc,
                    language=corrected_articles[0].language,
                    url=corrected_articles[0].url,
                    content_hash=competing_hash,
                    status="active",
                    content_reference=json.dumps(
                        competing_content.model_dump(mode="json"),
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                )
                session.add(competing)
                session.flush()
                raise DuplicateRecord("simulated concurrent revision insert")
            return original_append(repository, article)

        monkeypatch.setattr(NewsRepository, "append_revision", append_with_competing_revision)
        report = persist_articles(session, _news_config(), corrected_articles)
        session.commit()

        revisions = session.scalars(
            select(NewsArticleRevision).order_by(NewsArticleRevision.revision_no)
        ).all()
        assert (report.inserted, report.revisions, report.unchanged) == (1, 1, 0)
        assert [revision.revision_no for revision in revisions] == [1, 2, 3]
        assert revisions[1].content_hash != corrected_articles[0].content_hash
        assert revisions[2].content_hash == corrected_articles[0].content_hash
        assert revisions[2].content_reference is not None
        stored_content = json.loads(revisions[2].content_reference)
        assert stored_content["summary"] == corrected_articles[0].summary

    engine.dispose()


def test_agent_1_rejects_preexisting_transaction_before_broker_io() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    class NeverCalledClient:
        def symbol_metadata(self, symbol: str) -> object:
            raise AssertionError("broker I/O must not start inside an active transaction")

        def available_history(self, symbol: str, timeframe: Timeframe, *, max_bars: int) -> object:
            raise AssertionError("broker I/O must not start inside an active transaction")

    with Session(engine) as session:
        session.scalar(select(NewsAssessment).limit(1))
        assert session.in_transaction()
        with pytest.raises(RuntimeError, match="no active transaction"):
            MarketDataCollector(NeverCalledClient()).collect(
                session,
                symbols=("EURUSD",),
                timeframes=(Timeframe.M5,),
                max_bars=100,
            )

    engine.dispose()


def test_agent_03_to_agent_04_pipeline_collects_analyzes_and_reuses_assessment() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    class Provider:
        calls = 0
        received_contexts: list[dict[str, object]] = []

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            self.received_contexts.append(dict(context or {}))
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.2",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "source_reliability": "0.5",
                "freshness": "1",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)
    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="m4-pipeline-test-v1")  # type: ignore[arg-type]
    registry = NewsSourceRegistry((_news_config(),))
    fetch_calls: list[str] = []

    def fetcher(url: str, timeout: float, max_bytes: int, hosts: tuple[str, ...]) -> bytes:
        fetch_calls.append(url)
        assert hosts == ("news.example.test",)
        assert max_bytes == 2_000_000
        return _rss()

    with Session(engine) as session:
        collector = NewsCollectorRunner(session, registry)
        first_batch = collector.collect_all(
            ingested_at_utc=ingested_at,
            fetcher=fetcher,
            retry_attempts=0,
        )
        assert first_batch.attempted == 1
        assert first_batch.succeeded == 1
        assert first_batch.failed == 0
        assert first_batch.reports[0].inserted == 1
        session.commit()

        first_assessments = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=as_of
        )
        session.commit()

        assert len(first_assessments) == 1
        assert first_assessments[0].assessment.analysis_status == "analyzed"
        assert first_assessments[0].assessment.evidence_spans == ("Policy rate remains unchanged.",)
        assert first_assessments[0].reused_existing is False
        assert provider.received_contexts[0]["provider"] == "Fixture Wire"
        assert provider.received_contexts[0]["source_key"] == "fixture"

        second_batch = collector.collect_all(
            ingested_at_utc=ingested_at,
            fetcher=fetcher,
            retry_attempts=0,
        )
        assert second_batch.succeeded == 1
        assert second_batch.reports[0].unchanged == 1
        session.commit()

        second_assessments = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=as_of
        )
        session.commit()

        assert len(second_assessments) == 1
        assert second_assessments[0].reused_existing is True
        assert provider.calls == 1
        assert len(fetch_calls) == 2
        assert len(session.scalars(select(NewsAssessment)).all()) == 1
    engine.dispose()


def test_agent_03_to_agent_04_pipeline_recovers_after_transient_model_outage() -> None:
    from app.adapters.llm.openai_compatible import LocalModelError
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    class RecoveringProvider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            assert title == "Central bank statement"
            assert text == "Policy rate remains unchanged."
            assert context is not None
            assert context["source_key"] == "fixture"
            if self.calls == 1:
                raise LocalModelError("local model temporarily unavailable")
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.2",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "freshness": "1",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 27, 10, 5, tzinfo=UTC)
    provider = RecoveringProvider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="m4-recovery-test-v1")  # type: ignore[arg-type]
    registry = NewsSourceRegistry((_news_config(),))
    fetch_calls = 0

    def fetcher(url: str, timeout: float, max_bytes: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal fetch_calls
        fetch_calls += 1
        return _rss()

    with Session(engine) as collector_session:
        batch = NewsCollectorRunner(collector_session, registry).collect_all(
            ingested_at_utc=ingested_at,
            fetcher=fetcher,
            retry_attempts=0,
        )
        collector_session.commit()
        assert (batch.attempted, batch.succeeded, batch.failed) == (1, 1, 0)
        assert batch.reports[0].inserted == 1
        assert len(collector_session.scalars(select(NewsArticleRevision)).all()) == 1

    # First analysis records an auditable abstention; it must not become a cache hit.
    with Session(engine) as interrupted_model_session:
        first = NewsIntelligenceService(interrupted_model_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        interrupted_model_session.commit()
        assert len(first) == 1
        assert first[0].assessment.analysis_status == "abstained"
        assert first[0].assessment.abstention_reason == "local_model_unavailable"
        assert first[0].reused_existing is False
        assert provider.calls == 1

    # A fresh worker/session retries the same persisted revision after the model recovers.
    with Session(engine) as recovered_session:
        recovered = NewsIntelligenceService(recovered_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        recovered_session.commit()
        assert len(recovered) == 1
        assert recovered[0].assessment.analysis_status == "analyzed"
        assert recovered[0].assessment.evidence_spans == ("Policy rate remains unchanged.",)
        assert recovered[0].reused_existing is False
        assert provider.calls == 2

    # A subsequent restart reuses the successful immutable assessment.
    with Session(engine) as verification_session:
        cached = NewsIntelligenceService(verification_session, analyzer).analyze_available(
            as_of_utc=ingested_at
        )
        verification_session.commit()
        assessments = verification_session.scalars(
            select(NewsAssessment).order_by(NewsAssessment.id)
        ).all()
        assert len(cached) == 1
        assert cached[0].assessment.analysis_status == "analyzed"
        assert cached[0].reused_existing is True
        assert provider.calls == 2
        assert fetch_calls == 1
        assert len(assessments) == 2
        assert assessments[0].assessment["abstention_reason"] == "local_model_unavailable"
        assert assessments[1].assessment["analysis_status"] == "analyzed"
        assert len(verification_session.scalars(select(NewsArticleRevision)).all()) == 1

    engine.dispose()


def test_agent_03_to_agent_04_pipeline_keeps_article_corrections_point_in_time() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner

    original_summary = "Policy rate remains unchanged."
    corrected_summary = "Policy rate increased by 0.25 percentage points."

    class RevisionAwareProvider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            assert title == "Central bank statement"
            if text == original_summary:
                return {
                    "entities": ["Federal Reserve"],
                    "instruments": ["EURUSD"],
                    "event_category": "central_bank",
                    "sentiment": "neutral",
                    "direction": "unknown",
                    "impact_magnitude": "0.2",
                    "relevance": "0.8",
                    "materiality": "0.6",
                    "expected_horizon": "intraday",
                    "freshness": "1",
                    "uncertainty": "0.2",
                    "evidence_spans": [original_summary],
                }
            assert text == corrected_summary
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "negative",
                "direction": "bearish",
                "impact_magnitude": "0.7",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "freshness": "1",
                "uncertainty": "0.3",
                "evidence_spans": [corrected_summary],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    first_ingested_at = datetime(2026, 12, 27, 10, 5, tzinfo=UTC)
    correction_ingested_at = first_ingested_at + timedelta(minutes=10)
    provider = RevisionAwareProvider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="m4-revision-pit-v1")  # type: ignore[arg-type]
    payloads = [_rss(original_summary), _rss(corrected_summary)]
    fetch_calls = 0

    def fetcher(url: str, timeout: float, max_bytes: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal fetch_calls
        payload = payloads[fetch_calls]
        fetch_calls += 1
        return payload

    with Session(engine) as session:
        first_batch = NewsCollectorRunner(
            session, NewsSourceRegistry((_news_config(),))
        ).collect_all(
            ingested_at_utc=first_ingested_at,
            fetcher=fetcher,
            retry_attempts=0,
        )
        session.commit()
        assert first_batch.reports[0].inserted == 1
        assert first_batch.reports[0].revisions == 0

        first_analysis = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=first_ingested_at
        )
        session.commit()
        assert len(first_analysis) == 1
        assert first_analysis[0].assessment.evidence_spans == (original_summary,)
        assert first_analysis[0].reused_existing is False
        first_revision_id = first_analysis[0].article_revision_id

        correction_batch = NewsCollectorRunner(
            session, NewsSourceRegistry((_news_config(),))
        ).collect_all(
            ingested_at_utc=correction_ingested_at,
            fetcher=fetcher,
            retry_attempts=0,
        )
        session.commit()
        assert correction_batch.reports[0].inserted == 1
        assert correction_batch.reports[0].revisions == 1

        # A historical query after the correction was ingested must still see
        # revision 1 because revision 2 was not yet available at this boundary.
        historical = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=first_ingested_at
        )
        session.commit()
        assert len(historical) == 1
        assert historical[0].article_revision_id == first_revision_id
        assert historical[0].assessment.evidence_spans == (original_summary,)
        assert historical[0].reused_existing is True
        assert provider.calls == 1

        current = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=correction_ingested_at
        )
        session.commit()
        assert len(current) == 1
        assert current[0].article_revision_id != first_revision_id
        assert current[0].assessment.evidence_spans == (corrected_summary,)
        assert current[0].assessment.direction == "bearish"
        assert current[0].reused_existing is False
        assert provider.calls == 2

        revisions = session.scalars(
            select(NewsArticleRevision).order_by(NewsArticleRevision.revision_no)
        ).all()
        assessments = session.scalars(select(NewsAssessment).order_by(NewsAssessment.id)).all()
        assert [revision.revision_no for revision in revisions] == [1, 2]
        assert [assessment.article_revision_id for assessment in assessments] == [
            first_revision_id,
            current[0].article_revision_id,
        ]
        assert len(revisions) == 2
        assert len(assessments) == 2
        assert fetch_calls == 2

    engine.dispose()


def test_agent_03_persists_versioned_article_content_contract() -> None:
    import json

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 27, 11, 0, tzinfo=UTC)

    with Session(engine) as session:
        report = ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        revision = session.scalar(select(NewsArticleRevision))
        assert report.inserted == 1
        assert revision is not None
        assert revision.content_reference is not None
        payload = json.loads(revision.content_reference)
        assert payload["schema_version"] == "2.0"
        assert payload["article_key"] == revision.article_key
        assert payload["revision_no"] == revision.revision_no
        assert payload["title"] == "Central bank statement"
        assert payload["summary"] == "Policy rate remains unchanged."
        assert payload["source_context"]["source_key"] == "fixture"
        assert payload["source_context"]["trust_basis"] == "unrated"
        from app.domain.contracts import NewsArticleContentV2

        assert NewsArticleContentV2.model_validate(payload).content_sha256 == revision.content_hash

    engine.dispose()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("schema_version", "3.0", "supported schema version"),
        ("article_key", "fixture:wrong-article", "identity does not match"),
        ("revision_no", 2, "identity does not match"),
    ],
)
def test_agent_04_rejects_unsupported_or_mismatched_article_contract(
    field: str,
    value: object,
    message: str,
) -> None:
    import json

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 27, 11, 5, tzinfo=UTC)
    analyzer = NewsIntelligenceAnalyzer(None, model_version="article-contract-test-v1")

    with Session(engine) as session:
        ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        revision = session.scalar(select(NewsArticleRevision))
        assert revision is not None and revision.content_reference is not None
        payload = json.loads(revision.content_reference)
        payload[field] = value
        revision.content_reference = json.dumps(payload, sort_keys=True)
        session.commit()

        with pytest.raises(ValueError, match=message):
            NewsIntelligenceService(session, analyzer).analyze_available(as_of_utc=ingested_at)
        assert len(session.scalars(select(NewsAssessment)).all()) == 0

    engine.dispose()


def test_agent_04_accepts_legacy_article_payload_as_schema_v1() -> None:
    import hashlib
    import json

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    ingested_at = datetime(2026, 12, 27, 11, 10, tzinfo=UTC)
    analyzer = NewsIntelligenceAnalyzer(None, model_version="legacy-article-contract-v1")

    with Session(engine) as session:
        ingest_feed(
            session,
            _news_config(),
            _rss(),
            ingested_at_utc=ingested_at,
        )
        session.commit()
        revision = session.scalar(select(NewsArticleRevision))
        assert revision is not None and revision.content_reference is not None
        payload = json.loads(revision.content_reference)
        legacy_payload = {"title": payload["title"], "summary": payload["summary"]}
        revision.content_reference = json.dumps(legacy_payload, sort_keys=True)
        revision.content_hash = hashlib.sha256(
            f"{legacy_payload['title']}\n{legacy_payload['summary']}".encode()
        ).hexdigest()
        session.commit()

        result = NewsIntelligenceService(session, analyzer).analyze_available(as_of_utc=ingested_at)
        session.commit()

        assert len(result) == 1
        assert result[0].assessment.schema_version == "1.1"
        assert result[0].assessment.analysis_status == "abstained"
        assert result[0].assessment.abstention_reason == "llm_disabled"
        assert len(session.scalars(select(NewsAssessment)).all()) == 1

    engine.dispose()


def test_agent_1_collection_audit_survives_caller_commit_and_rollback(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch
    from app.data.models import AuditEvent
    from app.services.mt5_data_bridge import HistoryIngestionReport
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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

    def fake_fetch(client, symbol, timeframe, *, max_bars):
        return metadata, HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fake_persist(session, symbol, timeframe, metadata_arg, batch):
        return HistoryIngestionReport(
            instrument=symbol,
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

    with Session(caller_engine) as session:
        committed_report = collector.collect(
            session, symbols=("EURUSD",), timeframes=(Timeframe.M5,), max_bars=10
        )[0]
        committed_run = committed_report.collection_run_id
        assert committed_run is not None
        with Session(audit_engine) as audit_session:
            before_commit = audit_session.scalars(
                select(AuditEvent).where(AuditEvent.correlation_id == committed_run)
            ).all()
            assert [row.event_type for row in before_commit] == [
                "market_data.collection.started",
                "market_data.collection.staged",
            ]
        session.commit()

    with Session(audit_engine) as audit_session:
        committed_events = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == committed_run)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in committed_events] == [
            "market_data.collection.started",
            "market_data.collection.staged",
            "market_data.collection.committed",
        ]

    with Session(caller_engine) as session:
        rolled_back_report = collector.collect(
            session, symbols=("EURUSD",), timeframes=(Timeframe.M5,), max_bars=10
        )[0]
        rolled_back_run = rolled_back_report.collection_run_id
        assert rolled_back_run is not None
        session.rollback()

    with Session(audit_engine) as audit_session:
        rolled_back_events = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == rolled_back_run)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in rolled_back_events] == [
            "market_data.collection.started",
            "market_data.collection.staged",
            "market_data.collection.rolled_back",
        ]

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_1_staged_audit_failure_still_records_caller_outcome(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch
    from app.data.models import AuditEvent
    from app.services.mt5_data_bridge import HistoryIngestionReport
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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
    run_ids: list[str] = []

    def fake_fetch(client, symbol, timeframe, *, max_bars):
        with Session(audit_engine) as audit_session:
            started = audit_session.scalar(
                select(AuditEvent)
                .where(AuditEvent.event_type == "market_data.collection.started")
                .order_by(AuditEvent.id.desc())
            )
            assert started is not None
            run_ids.append(started.correlation_id)
        return metadata, HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fake_persist(session, symbol, timeframe, metadata_arg, batch):
        return HistoryIngestionReport(
            instrument=symbol,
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

    real_append = collector_module._append_audit_event

    def fail_staged_event(factory, *, event_type, run_id, payload):
        if event_type == "market_data.collection.staged":
            raise RuntimeError("staged audit storage unavailable")
        real_append(factory, event_type=event_type, run_id=run_id, payload=payload)

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    monkeypatch.setattr(collector_module, "persist_history_batch", fake_persist)
    monkeypatch.setattr(collector_module, "_append_audit_event", fail_staged_event)
    collector = MarketDataCollector(client=object(), audit_session_factory=audit_factory)  # type: ignore[arg-type]

    for outcome in ("commit", "rollback"):
        with Session(caller_engine) as session:
            with pytest.raises(RuntimeError, match="staged audit storage unavailable"):
                collector.collect(
                    session,
                    symbols=("EURUSD",),
                    timeframes=(Timeframe.M5,),
                    max_bars=10,
                )
            run_id = run_ids[-1]
            if outcome == "commit":
                session.commit()
            else:
                session.rollback()

        with Session(audit_engine) as audit_session:
            events = audit_session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == run_id)
                .order_by(AuditEvent.id)
            ).all()
            assert [row.event_type for row in events] == [
                "market_data.collection.started",
                "market_data.collection.failed",
                f"market_data.collection.{'committed' if outcome == 'commit' else 'rolled_back'}",
            ]
            assert events[1].payload["phase"] == "audit_staged"

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_1_collection_does_not_fetch_when_start_audit_fails(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module

    fetch_called = False

    def fail_audit_factory():
        raise RuntimeError("audit database unavailable")

    def fake_fetch(*args, **kwargs):
        nonlocal fetch_called
        fetch_called = True
        raise AssertionError("broker fetch must not start")

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    collector = MarketDataCollector(
        client=object(),  # type: ignore[arg-type]
        audit_session_factory=fail_audit_factory,  # type: ignore[arg-type]
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(RuntimeError, match="audit database unavailable"):
            collector.collect(session, symbols=("EURUSD",), timeframes=(Timeframe.M5,), max_bars=10)
    assert fetch_called is False
    engine.dispose()


def test_agent_1_fetch_failure_is_persisted_as_safe_audit_event(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    def fail_fetch(*args, **kwargs):
        raise ConnectionError("sensitive broker response must not be copied to audit payload")

    monkeypatch.setattr(collector_module, "fetch_available_history", fail_fetch)
    collector = MarketDataCollector(client=object(), audit_session_factory=audit_factory)  # type: ignore[arg-type]
    with Session(caller_engine) as session:
        with pytest.raises(ConnectionError):
            collector.collect(session, symbols=("EURUSD",), timeframes=(Timeframe.M5,), max_bars=10)

    with Session(audit_engine) as audit_session:
        events = audit_session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [row.event_type for row in events] == [
            "market_data.collection.started",
            "market_data.collection.failed",
        ]
        assert events[-1].payload == {
            "collection_run_id": events[-1].correlation_id,
            "phase": "fetch",
            "error_type": "ConnectionError",
            "completed_fetch_pairs": 0,
        }
        assert "sensitive broker response" not in str(events[-1].payload)

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_1_persistence_failure_is_persisted_as_safe_audit_event(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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

    def fake_fetch(client, symbol, timeframe, *, max_bars):
        return metadata, HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fail_persist(*args, **kwargs):
        raise ValueError("sensitive persistence detail must not enter audit payload")

    monkeypatch.setattr(collector_module, "fetch_available_history", fake_fetch)
    monkeypatch.setattr(collector_module, "persist_history_batch", fail_persist)
    collector = MarketDataCollector(client=object(), audit_session_factory=audit_factory)  # type: ignore[arg-type]
    with Session(caller_engine) as session:
        with pytest.raises(ValueError):
            collector.collect(session, symbols=("EURUSD",), timeframes=(Timeframe.M5,), max_bars=10)

    with Session(audit_engine) as audit_session:
        events = audit_session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [row.event_type for row in events] == [
            "market_data.collection.started",
            "market_data.collection.failed",
        ]
        assert events[-1].payload["phase"] == "persist"
        assert events[-1].payload["error_type"] == "ValueError"
        assert "sensitive persistence detail" not in str(events[-1].payload)

    caller_engine.dispose()
    audit_engine.dispose()


def test_quant_report_explains_ichimoku_structure_and_data_quality() -> None:
    from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
    from scripts.quant_analysis_report import _build_report, _interpret

    as_of = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    values = {
        "market_regime": "uptrend",
        "rsi_14": Decimal("62"),
        "macd": Decimal("0.0012"),
        "macd_signal": Decimal("0.0008"),
        "ichimoku_price_vs_cloud": "above",
        "ichimoku_cloud_bias": "bullish",
        "ichimoku_tk_state": "bullish",
        "ichimoku_chikou_state": "bullish",
        "market_structure": "bullish",
        "breakout_state": "bullish_breakout",
        "adx_14": Decimal("28"),
        "data_quality_status": "gap_candidate",
    }
    notes = _interpret(values)
    joined_notes = " ".join(notes)
    assert "ابر ایچیموکو" in joined_notes
    assert "تنکان‌سن" in joined_notes
    assert "چیکو" in joined_notes
    assert "سقف بالاتر و کف بالاتر" in joined_notes
    assert "کاندید شکست صعودی" in joined_notes
    assert "فاصله کندلی" in joined_notes

    features = QuantFeatureSet(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        as_of_utc=as_of,
        feature_version="quant-v5",
        sample_size=100,
        values=values,
        warnings=(),
    )
    report = _build_report([("EURUSD", Timeframe.M5, features)], as_of)
    assert "- نسخه ویژگی‌ها: quant-v5" in report
    assert "تفسیر شاخص‌ها" in report
    assert "ابر ایچیموکو" in report


def test_agent_2_snapshot_hash_rejects_changed_manifest_and_tampering() -> None:
    from app.data.models import DatasetSnapshot
    from app.data.snapshots import SnapshotService

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    query_spec = {
        "agent": "agent_02_quant_analysis",
        "instrument": "EURUSD",
        "timeframe": "M5",
        "feature_version": "quant-v5",
    }
    members = [
        {
            "domain": "market",
            "record_id": "eurusd-m5-2026-12-27T11:55:00Z#r1",
            "content_hash": "a" * 64,
        }
    ]
    with Session(engine) as session:
        service = SnapshotService(session)
        snapshot = service.get_or_create(
            snapshot_key="agent-02-integrity-fixture",
            as_of_utc=as_of,
            query_spec=query_spec,
            members=members,
        )
        session.commit()
        snapshot_id = snapshot.id
        assert SnapshotService.verify(snapshot)

        changed_members = [
            {
                **members[0],
                "content_hash": "b" * 64,
            }
        ]
        with pytest.raises(ValueError, match="different source data"):
            service.get_or_create(
                snapshot_key="agent-02-integrity-fixture",
                as_of_utc=as_of,
                query_spec=query_spec,
                members=changed_members,
            )

        stored = session.get(DatasetSnapshot, snapshot_id)
        assert stored is not None
        stored.query_spec = {**stored.query_spec, "feature_version": "tampered"}
        session.commit()
        assert not SnapshotService.verify(stored)

        with pytest.raises(ValueError, match="failed hash verification"):
            service.get_or_create(
                snapshot_key="agent-02-integrity-fixture",
                as_of_utc=as_of,
                query_spec=query_spec,
                members=members,
            )
    engine.dispose()


def test_agent_03_reuses_audit_listeners_across_session_transactions(monkeypatch) -> None:
    import app.agents.agent_03_news_collector.runner as runner_module
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    registrations = 0

    with Session(caller_engine) as session:
        real_listen = runner_module.event.listen

        def count_listeners(target, identifier, fn, *args, **kwargs):
            nonlocal registrations
            if target is session and identifier in {
                "after_commit",
                "after_rollback",
                "after_transaction_end",
            }:
                registrations += 1
            return real_listen(target, identifier, fn, *args, **kwargs)

        monkeypatch.setattr(runner_module.event, "listen", count_listeners)
        runner = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        )
        run_ids = []
        for _ in range(3):
            batch = runner.collect_all(
                fetcher=lambda url, timeout, limit, hosts: _rss(),
                retry_attempts=0,
                sleep_fn=lambda delay: None,
            )
            run_ids.append(batch.run_id)
            session.commit()
            assert session.info.get("agent_03_news_audit_listener_attached") is True
            assert session.info.get("agent_03_news_audit_pending_outcomes") == []

        assert registrations == 3

    with audit_factory() as audit_session:
        for run_id in run_ids:
            events = audit_session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == run_id)
                .order_by(AuditEvent.id)
            ).all()
            assert [row.event_type for row in events] == [
                "news.feed.started",
                "news.feed.staged",
                "news.feed.committed",
            ]

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_staged_audit_failure_records_failure_and_caller_outcome(monkeypatch) -> None:
    import app.agents.agent_03_news_collector.runner as runner_module
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    real_append = runner_module._append_audit_event

    def fail_staged(factory, *, event_type, run_id, payload):
        if event_type == "news.feed.staged":
            raise RuntimeError("staged audit storage unavailable")
        real_append(factory, event_type=event_type, run_id=run_id, payload=payload)

    monkeypatch.setattr(runner_module, "_append_audit_event", fail_staged)
    with Session(caller_engine) as session:
        runner = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        )
        with pytest.raises(RuntimeError, match="staged audit storage unavailable"):
            runner.collect_all(
                fetcher=lambda url, timeout, limit, hosts: _rss(),
                retry_attempts=0,
            )
        with audit_factory() as audit_session:
            started = audit_session.scalar(
                select(AuditEvent).where(AuditEvent.event_type == "news.feed.started")
            )
            assert started is not None
            run_id = started.correlation_id
            failed = audit_session.scalar(
                select(AuditEvent).where(
                    AuditEvent.correlation_id == run_id,
                    AuditEvent.event_type == "news.feed.failed",
                )
            )
            assert failed is not None
            assert failed.payload["phase"] == "audit_staged"
            assert failed.payload["error_type"] == "RuntimeError"
        session.commit()

    with audit_factory() as audit_session:
        events = audit_session.scalars(
            select(AuditEvent).where(AuditEvent.correlation_id == run_id).order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.failed",
            "news.feed.committed",
        ]

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_session_close_records_implicit_rollback() -> None:
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy import event
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")

    @event.listens_for(caller_engine, "connect")
    def disable_sqlite_legacy_transaction_control(dbapi_connection, connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(caller_engine, "begin")
    def emit_explicit_begin(connection):
        connection.exec_driver_sql("BEGIN")

    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    session = Session(caller_engine)
    batch = NewsCollectorRunner(
        session,
        NewsSourceRegistry((_news_config(),)),
        audit_session_factory=audit_factory,
    ).collect_all(
        fetcher=lambda url, timeout, limit, hosts: _rss(),
        retry_attempts=0,
    )

    # Closing an uncommitted SQLAlchemy Session implicitly rolls back its outer
    # transaction; the durable feed audit must not remain indefinitely staged.
    session.close()

    with audit_factory() as audit_session:
        events = audit_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.correlation_id == batch.run_id)
            .order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.staged",
            "news.feed.rolled_back",
        ]

    with Session(caller_engine) as verification:
        assert verification.scalars(select(NewsArticleRevision)).all() == []

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_rejects_article_without_stable_id_or_link() -> None:
    payload = (
        _rss()
        .replace(b"<guid>fixture-central-bank-1</guid>", b"")
        .replace(
            b"<link>https://news.example.test/story/1</link>",
            b"",
        )
    )
    with pytest.raises(NewsFeedError, match="stable id or absolute HTTPS link"):
        parse_feed(
            _news_config(),
            payload,
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
        )


def test_agent_03_rejects_duplicate_article_identity_within_one_feed() -> None:
    payload = _rss()
    item_start = payload.index(b"<item>")
    item_end = payload.index(b"</item>") + len(b"</item>")
    duplicate_item = payload[item_start:item_end]
    duplicated = payload.replace(b"</channel>", duplicate_item + b"</channel>")
    with pytest.raises(NewsFeedError, match="duplicate article identity"):
        parse_feed(
            _news_config(),
            duplicated,
            ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
        )


@pytest.mark.parametrize(
    ("failure_target", "expected_phase"),
    [("fetch_feed_payload", "fetch"), ("parse_feed", "parse")],
)
def test_agent_03_audits_unexpected_fetch_and_parse_failures(
    monkeypatch,
    failure_target: str,
    expected_phase: str,
) -> None:
    import app.agents.agent_03_news_collector.runner as runner_module
    from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
    from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
    from app.data.models import AuditEvent
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)

    def unexpected_failure(*args, **kwargs):
        raise RuntimeError("sensitive internal exception detail")

    monkeypatch.setattr(runner_module, failure_target, unexpected_failure)
    with Session(caller_engine) as session:
        runner = NewsCollectorRunner(
            session,
            NewsSourceRegistry((_news_config(),)),
            audit_session_factory=audit_factory,
        )
        with pytest.raises(RuntimeError, match="sensitive internal exception detail"):
            runner.collect_all(
                fetcher=lambda url, timeout, limit, hosts: _rss(),
                retry_attempts=0,
            )

    with audit_factory() as audit_session:
        events = audit_session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [row.event_type for row in events] == [
            "news.feed.started",
            "news.feed.failed",
        ]
        assert events[-1].payload["phase"] == expected_phase
        assert events[-1].payload["error_type"] == "RuntimeError"
        assert "sensitive internal exception detail" not in str(events[-1].payload)

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_01_session_close_records_implicit_rollback(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch
    from app.agents.agent_01_market_data.collector import MarketDataCollector
    from app.data.models import AuditEvent
    from app.services.mt5_data_bridge import HistoryIngestionReport
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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

    def fake_fetch(client, symbol, timeframe, *, max_bars):
        return metadata, HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fake_persist(session, symbol, timeframe, metadata_arg, batch):
        return HistoryIngestionReport(
            instrument=symbol,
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
    session = Session(caller_engine)
    reports = MarketDataCollector(
        client=object(),  # type: ignore[arg-type]
        audit_session_factory=audit_factory,
    ).collect(
        session,
        symbols=("EURUSD",),
        timeframes=(Timeframe.M5,),
        max_bars=10,
    )
    run_id = reports[0].collection_run_id
    assert run_id is not None
    session.close()

    with audit_factory() as audit_session:
        events = audit_session.scalars(
            select(AuditEvent).where(AuditEvent.correlation_id == run_id).order_by(AuditEvent.id)
        ).all()
        assert [row.event_type for row in events] == [
            "market_data.collection.started",
            "market_data.collection.staged",
            "market_data.collection.rolled_back",
        ]

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_01_reuses_audit_listeners_across_session_transactions(monkeypatch) -> None:
    import app.agents.agent_01_market_data.collector as collector_module
    from app.adapters.mt5.client import BrokerSymbolMetadata, HistoryBatch
    from app.agents.agent_01_market_data.collector import MarketDataCollector
    from app.data.models import AuditEvent
    from app.services.mt5_data_bridge import HistoryIngestionReport
    from sqlalchemy.orm import sessionmaker

    caller_engine = create_engine("sqlite://")
    audit_engine = create_engine("sqlite://")
    Base.metadata.create_all(caller_engine)
    Base.metadata.create_all(audit_engine)
    audit_factory = sessionmaker(bind=audit_engine, autoflush=False, expire_on_commit=False)
    metadata = BrokerSymbolMetadata(
        symbol="EURUSD",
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

    def fake_fetch(client, symbol, timeframe, *, max_bars):
        return metadata, HistoryBatch(
            instrument=symbol,
            timeframe=timeframe,
            bars=(),
            requested_max_bars=max_bars,
            terminal_max_bars=1000,
            limit_reached=False,
        )

    def fake_persist(session, symbol, timeframe, metadata_arg, batch):
        return HistoryIngestionReport(
            instrument=symbol,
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
    registrations = 0
    session = Session(caller_engine)
    real_listen = collector_module.event.listen

    def count_listeners(target, identifier, fn, *args, **kwargs):
        nonlocal registrations
        if target is session and identifier in {
            "after_commit",
            "after_rollback",
            "after_transaction_end",
        }:
            registrations += 1
        return real_listen(target, identifier, fn, *args, **kwargs)

    monkeypatch.setattr(collector_module.event, "listen", count_listeners)
    collector = MarketDataCollector(
        client=object(),  # type: ignore[arg-type]
        audit_session_factory=audit_factory,
    )
    run_ids = []
    for _ in range(3):
        reports = collector.collect(
            session,
            symbols=("EURUSD",),
            timeframes=(Timeframe.M5,),
            max_bars=10,
        )
        run_id = reports[0].collection_run_id
        assert run_id is not None
        run_ids.append(run_id)
        session.commit()
        assert session.info.get("agent_01_market_data_audit_listener_attached") is True
        assert session.info.get("agent_01_market_data_audit_pending_outcomes") == []

    assert registrations == 3
    session.close()

    with audit_factory() as audit_session:
        for run_id in run_ids:
            events = audit_session.scalars(
                select(AuditEvent)
                .where(AuditEvent.correlation_id == run_id)
                .order_by(AuditEvent.id)
            ).all()
            assert [row.event_type for row in events] == [
                "market_data.collection.started",
                "market_data.collection.staged",
                "market_data.collection.committed",
            ]

    caller_engine.dispose()
    audit_engine.dispose()


def test_agent_03_source_health_limit_is_applied_per_source() -> None:
    from app.agents.agent_03_news_collector.health import load_news_source_health
    from app.data.models import AuditEvent

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    base = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)
    events = [
        AuditEvent(
            actor="agent_03_news_collector",
            event_type=event_type,
            correlation_id=f"busy-{index}",
            occurred_at_utc=base + timedelta(minutes=index),
            payload={"source_key": "busy_source", "error_type": "RuntimeError"}
            if event_type == "news.feed.failed"
            else {"source_key": "busy_source"},
        )
        for index, event_type in enumerate(
            (
                "news.feed.started",
                "news.feed.failed",
                "news.feed.started",
                "news.feed.failed",
            )
        )
    ]
    events.extend(
        (
            AuditEvent(
                actor="agent_03_news_collector",
                event_type="news.feed.started",
                correlation_id="quiet-start",
                occurred_at_utc=base - timedelta(days=2),
                payload={"source_key": "quiet_source"},
            ),
            AuditEvent(
                actor="agent_03_news_collector",
                event_type="news.feed.committed",
                correlation_id="quiet-start",
                occurred_at_utc=base - timedelta(days=2) + timedelta(seconds=1),
                payload={"source_key": "quiet_source"},
            ),
        )
    )
    with Session(engine) as session:
        session.add_all(events)
        session.commit()
        health = load_news_source_health(session, limit=2)

    by_source = {item.source_key: item for item in health}
    assert set(by_source) == {"busy_source", "quiet_source"}
    assert by_source["busy_source"].status == "degraded"
    last_attempt = by_source["busy_source"].last_attempted_at_utc
    assert last_attempt is not None
    assert last_attempt.replace(tzinfo=UTC) == base + timedelta(minutes=2)
    assert by_source["busy_source"].last_error_type == "RuntimeError"
    assert by_source["busy_source"].consecutive_failures == 1
    assert by_source["quiet_source"].status == "healthy"
    assert by_source["quiet_source"].last_success_at_utc is not None
    engine.dispose()


def test_agent_03_parses_atom_feed_and_normalizes_entry_metadata() -> None:
    payload = (
        b'<?xml version="1.0"?>'
        b'<feed xmlns="http://www.w3.org/2005/Atom">'
        b"<entry>"
        b"<id>tag:publisher.example.test,2026:article-1</id>"
        b"<title>Central bank statement</title>"
        b"<summary>Policy rate remains unchanged.</summary>"
        b"<updated>2026-12-21T10:00:00Z</updated>"
        b'<link rel="alternate" href="https://publisher.example.test/story/1"/>'
        b"</entry>"
        b"</feed>"
    )
    ingested_at = datetime(2026, 12, 21, 10, 5, tzinfo=UTC)
    articles = parse_feed(_news_config(), payload, ingested_at_utc=ingested_at)

    assert len(articles) == 1
    assert articles[0].title == "Central bank statement"
    assert articles[0].summary == "Policy rate remains unchanged."
    assert articles[0].url == "https://publisher.example.test/story/1"
    assert articles[0].published_at_utc == datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    assert articles[0].ingested_at_utc == ingested_at
    assert articles[0].article_key.startswith("fixture:")


def test_agent_03_atom_prefers_html_alternate_over_self_and_enclosure_links() -> None:
    payload = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        b"<id>tag:publisher.example.test,2026:article-2</id>"
        b"<title>Central bank statement</title>"
        b"<updated>2026-12-21T10:00:00Z</updated>"
        b'<link rel="self" href="https://publisher.example.test/feed/entry/2"/>'
        b'<link rel="alternate" type="application/atom+xml" '
        b'href="https://publisher.example.test/entry/2.atom"/>'
        b'<link rel="enclosure" type="audio/mpeg" '
        b'href="https://publisher.example.test/audio/2.mp3"/>'
        b'<link rel="alternate" type="text/html; charset=utf-8" '
        b'href="https://publisher.example.test/story/2"/>'
        b"</entry></feed>"
    )
    articles = parse_feed(
        _news_config(),
        payload,
        ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert len(articles) == 1
    assert articles[0].url == "https://publisher.example.test/story/2"


def test_agent_03_atom_self_link_is_not_misclassified_as_article_url() -> None:
    payload = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        b"<id>tag:publisher.example.test,2026:article-3</id>"
        b"<title>Central bank statement</title>"
        b"<updated>2026-12-21T10:00:00Z</updated>"
        b'<link rel="self" href="https://publisher.example.test/feed/entry/3"/>'
        b"</entry></feed>"
    )
    articles = parse_feed(
        _news_config(),
        payload,
        ingested_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert len(articles) == 1
    assert articles[0].url is None


def test_agent_03_rejects_utf16_xml_before_dtd_declaration_scan() -> None:
    payload = (
        '<!DOCTYPE rss [<!ENTITY x "expanded">]>'
        "<rss><channel><item><title>&x;</title></item></channel></rss>"
    ).encode("utf-16")

    with pytest.raises(NewsFeedError, match="encoding"):
        parse_feed(_news_config(), payload)


def test_agent_4_does_not_reuse_cached_assessment_without_valid_evidence() -> None:
    class Provider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.4",
                "relevance": "0.8",
                "materiality": "0.6",
                "expected_horizon": "intraday",
                "source_reliability": "0.9",
                "freshness": "1",
                "uncertainty": "0.3",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="cache-evidence-v1")  # type: ignore[arg-type]
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)

    with Session(engine) as session:
        ingest_feed(session, _news_config(), _rss(), ingested_at_utc=as_of)
        service = NewsIntelligenceService(session, analyzer)
        first = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(first) == 1 and first[0].reused_existing is False
        assert provider.calls == 1

        cached = session.scalar(select(NewsAssessment))
        assert cached is not None
        cached.assessment = {**cached.assessment, "evidence_spans": []}
        session.commit()

        second = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(second) == 1 and second[0].reused_existing is False
        assert second[0].assessment.evidence_spans == ("Policy rate remains unchanged.",)
        assert provider.calls == 2
        assessments = session.scalars(select(NewsAssessment).order_by(NewsAssessment.id)).all()
        assert len(assessments) == 2

    engine.dispose()


def test_agent_4_normalizes_taxonomy_symbols_and_derives_confidence() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "entities": ["Federal Reserve", " federal reserve "],
                "instruments": [" EURUSD_i ", "EURUSD_I", "XAUUSD_i"],
                "event_category": "monetary-policy",
                "sentiment": "neutral",
                "direction": "unknown",
                "relevance": "0.9",
                "materiality": "0.65",
                "impact_magnitude": "0.7",
                "confidence": "0.99",
                "expected_horizon": "short-term",
                "source_reliability": "0.9",
                "source_reliability_calibrated": True,
                "semantic_scores_calibrated": True,
                "freshness": "0.9",
                "uncertainty": "0.25",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="taxonomy-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:taxonomy",
        title="Policy decision",
        text="Policy rate remains unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "analyzed"
    assert result.schema_version == "1.1"
    assert result.event_category == "central_bank"
    assert result.expected_horizon == "short_term"
    assert result.entities == ("Federal Reserve",)
    assert result.instruments == ("EURUSD_i", "XAUUSD_i")
    assert result.relevance == Decimal("0.9")
    assert result.materiality == Decimal("0.65")
    assert result.confidence == Decimal("0.75")
    assert result.source_reliability == Decimal("0.5")
    assert result.source_reliability_calibrated is False
    assert result.semantic_scores_calibrated is False
    from app.agents.agent_04_news_intelligence.analysis import NewsIntelligence

    schema = NewsIntelligence.model_json_schema()
    assert {"relevance", "materiality"}.issubset(set(schema["required"]))


def test_agent_4_abstains_when_semantic_scores_are_missing() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "impact_magnitude": "0.2",
                "expected_horizon": "intraday",
                "source_reliability": "0.5",
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="missing-scores-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:missing-scores",
        title="Policy decision",
        text="Policy rate remains unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "invalid_model_output"
    assert result.relevance == Decimal("0")
    assert result.materiality == Decimal("0")
    assert result.confidence == Decimal("0")


def test_agent_4_rejects_unrecognized_impact_horizon() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "relevance": "0.8",
                "materiality": "0.6",
                "impact_magnitude": "0.2",
                "expected_horizon": "weekly-ish",
                "source_reliability": "0.5",
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="invalid-horizon-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:invalid-horizon",
        title="Policy decision",
        text="Policy rate remains unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "invalid_model_output"
    assert result.expected_horizon == "unknown"


def test_agent_4_rejects_unrecognized_event_category() -> None:
    class Provider:
        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            return {
                "event_category": "unmapped_event",
                "sentiment": "neutral",
                "direction": "unknown",
                "relevance": "0.8",
                "materiality": "0.6",
                "impact_magnitude": "0.2",
                "expected_horizon": "intraday",
                "source_reliability": "0.5",
                "freshness": "0.9",
                "uncertainty": "0.2",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    analyzer = NewsIntelligenceAnalyzer(Provider(), model_version="invalid-category-v1")  # type: ignore[arg-type]
    result = analyzer.analyze(
        article_key="wire:invalid-category",
        title="Policy decision",
        text="Policy rate remains unchanged.",
        assessed_at_utc=datetime(2026, 12, 21, 10, 5, tzinfo=UTC),
    )

    assert result.analysis_status == "abstained"
    assert result.abstention_reason == "invalid_model_output"
    assert result.event_category == "unclassified"


def test_agent_4_reanalyzes_legacy_schema_1_assessment() -> None:
    class Provider:
        calls = 0

        def analyze(
            self,
            *,
            title: str,
            text: str,
            schema: object,
            context: dict[str, object] | None = None,
        ) -> dict[str, object]:
            self.calls += 1
            return {
                "entities": ["Federal Reserve"],
                "instruments": ["EURUSD_i"],
                "event_category": "central_bank",
                "sentiment": "neutral",
                "direction": "unknown",
                "relevance": "0.8",
                "materiality": "0.6",
                "impact_magnitude": "0.4",
                "expected_horizon": "intraday",
                "source_reliability": "0.9",
                "freshness": "1",
                "uncertainty": "0.3",
                "evidence_spans": ["Policy rate remains unchanged."],
            }

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    provider = Provider()
    analyzer = NewsIntelligenceAnalyzer(provider, model_version="legacy-cache-v1")
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)

    with Session(engine) as session:
        ingest_feed(session, _news_config(), _rss(), ingested_at_utc=as_of)
        service = NewsIntelligenceService(session, analyzer)
        first = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(first) == 1 and first[0].reused_existing is False
        assert provider.calls == 1

        cached = session.scalar(select(NewsAssessment))
        assert cached is not None
        legacy_payload = {
            key: value
            for key, value in cached.assessment.items()
            if key not in {"relevance", "materiality", "confidence", "semantic_scores_calibrated"}
        }
        legacy_payload["schema_version"] = "1.0"
        cached.assessment = legacy_payload
        session.commit()

        second = service.analyze_available(as_of_utc=as_of)
        session.commit()
        assert len(second) == 1 and second[0].reused_existing is False
        assert second[0].assessment.schema_version == "1.1"
        assert second[0].assessment.relevance == Decimal("0.8")
        assert provider.calls == 2

    engine.dispose()


def test_agent_4_model_output_schema_excludes_persisted_provenance_fields() -> None:
    from app.agents.agent_04_news_intelligence.analysis import (
        NewsIntelligence,
        NewsIntelligenceOutput,
    )

    output_schema = NewsIntelligenceOutput.model_json_schema()
    output_properties = set(output_schema["properties"])
    output_required = set(output_schema["required"])
    persisted_properties = set(NewsIntelligence.model_json_schema()["properties"])

    assert {"relevance", "materiality", "impact_magnitude"}.issubset(output_required)
    assert {
        "article_key",
        "model_version",
        "assessed_at_utc",
        "source_reliability",
        "source_metadata_sha256",
        "confidence",
    }.isdisjoint(output_properties)
    assert {"article_key", "model_version", "assessed_at_utc"}.issubset(
        persisted_properties
    )
