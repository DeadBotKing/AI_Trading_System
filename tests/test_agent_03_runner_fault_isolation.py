"""Agent 3 per-source fault isolation regression tests."""

from datetime import UTC, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
from app.agents.agent_03_news_collector.rss import NewsSourceConfig
from app.data.models import Base, NewsArticleRevision


def _config(key: str, host: str) -> NewsSourceConfig:
    return NewsSourceConfig(
        source_key=key,
        provider=key,
        feed_url=f"https://{host}/rss.xml",
        allowed_hosts=(host,),
        terms_reference=f"https://{host}/terms",
    )


def _rss() -> bytes:
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><item>'
        "<title>Central bank statement</title>"
        "<guid>fixture-story-1</guid>"
        "<description>Policy rate remains unchanged.</description>"
        "<link>https://publisher.example.test/story/1</link>"
        "<pubDate>Thu, 24 Dec 2026 00:00:00 +0000</pubDate>"
        "</item></channel></rss>"
    ).encode()


def test_invalid_transport_payload_is_reported_and_next_feed_continues() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            _config("invalid_payload", "invalid.example.test"),
            _config("healthy_feed", "healthy.example.test"),
        )
    )
    calls: list[str] = []

    with Session(engine) as session:

        def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
            calls.append(url)
            assert not session.in_nested_transaction(), "network fetch must not hold a savepoint"
            if "invalid.example.test" in url:
                return "not bytes"  # type: ignore[return-value]
            return _rss()

        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
        )
        session.commit()

        assert report.attempted == 2
        assert report.succeeded == 1
        assert report.failed == 1
        assert report.errors[0].source_key == "invalid_payload"
        assert report.errors[0].error_type == "ValueError"
        assert calls == [
            "https://invalid.example.test/rss.xml",
            "https://healthy.example.test/rss.xml",
        ]
        rows = session.scalars(select(NewsArticleRevision)).all()
        assert len(rows) == 1
        assert rows[0].article_key.startswith("healthy_feed:")

    engine.dispose()
