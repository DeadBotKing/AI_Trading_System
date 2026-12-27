"""Agent 3 per-source fault isolation regression tests."""

from datetime import UTC, datetime

import pytest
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



def test_malformed_feed_is_isolated_and_later_sources_still_persist() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            _config("malformed_feed", "malformed.example.test"),
            _config("healthy_after_malformed", "healthy.example.test"),
        )
    )

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        if "malformed.example.test" in url:
            return b"<rss><channel><item>"
        return _rss()

    with Session(engine) as session:
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
        )
        session.commit()

        assert (report.attempted, report.succeeded, report.failed) == (2, 1, 1)
        assert report.errors[0].source_key == "malformed_feed"
        assert report.errors[0].error_type == "NewsFeedError"
        rows = session.scalars(select(NewsArticleRevision)).all()
        assert len(rows) == 1
        assert rows[0].article_key.startswith("healthy_after_malformed:")

    engine.dispose()


def test_runner_propagates_persistence_failure_instead_of_reporting_feed_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.agents.agent_03_news_collector.runner as runner_module

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry((_config("database_failure", "db.example.test"),))

    def fail_persistence(*args: object, **kwargs: object) -> object:
        raise RuntimeError("database write failed")

    monkeypatch.setattr(runner_module, "persist_articles", fail_persistence)

    with Session(engine) as session:
        with pytest.raises(RuntimeError, match="database write failed"):
            NewsCollectorRunner(session, registry).collect_all(
                ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
                fetcher=lambda url, timeout, limit, hosts: _rss(),
            )

    engine.dispose()


def test_transient_feed_failure_retries_without_repeating_other_sources() -> None:
    from app.agents.agent_03_news_collector.service import TransientNewsFeedError

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry((_config("retry_feed", "retry.example.test"),))
    attempts = 0

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TransientNewsFeedError("temporary upstream failure")
        return _rss()

    with Session(engine) as session:
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
            retry_attempts=1,
            retry_backoff_seconds=0,
            sleep_fn=lambda _: None,
        )
        session.commit()

        assert attempts == 2
        assert (report.attempted, report.succeeded, report.failed) == (1, 1, 0)
        rows = session.scalars(select(NewsArticleRevision)).all()
        assert len(rows) == 1
    engine.dispose()


def test_runner_restart_reuses_previously_committed_feed_articles() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry((_config("restart_feed", "restart.example.test"),))
    ingested_at = datetime(2026, 12, 24, 0, 5, tzinfo=UTC)
    fetch_calls = 0

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal fetch_calls
        fetch_calls += 1
        return _rss()

    with Session(engine) as first_session:
        first = NewsCollectorRunner(first_session, registry).collect_all(
            ingested_at_utc=ingested_at,
            fetcher=fetcher,
        )
        first_session.commit()

    # Simulate a process restart: a fresh SQLAlchemy Session reruns the same
    # configured source after the first batch has committed.
    with Session(engine) as restarted_session:
        second = NewsCollectorRunner(restarted_session, registry).collect_all(
            ingested_at_utc=ingested_at,
            fetcher=fetcher,
        )
        restarted_session.commit()

        assert (first.succeeded, first.reports[0].inserted) == (1, 1)
        assert (second.succeeded, second.reports[0].inserted) == (1, 0)
        assert second.reports[0].unchanged == 1
        assert fetch_calls == 2
        rows = restarted_session.scalars(select(NewsArticleRevision)).all()
        assert len(rows) == 1
    engine.dispose()

def test_exhausted_transient_feed_isolated_from_later_healthy_source() -> None:
    from app.agents.agent_03_news_collector.service import TransientNewsFeedError

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            _config("unavailable_feed", "unavailable.example.test"),
            _config("healthy_after_retry_exhaustion", "healthy.example.test"),
        )
    )
    attempts: dict[str, int] = {}

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        key = "unavailable" if "unavailable.example.test" in url else "healthy"
        attempts[key] = attempts.get(key, 0) + 1
        if key == "unavailable":
            raise TransientNewsFeedError("upstream remains unavailable")
        return _rss()

    with Session(engine) as session:
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
            retry_attempts=2,
            retry_backoff_seconds=0,
            sleep_fn=lambda _: None,
        )
        session.commit()

        assert attempts == {"unavailable": 3, "healthy": 1}
        assert (report.attempted, report.succeeded, report.failed) == (2, 1, 1)
        assert report.errors[0].source_key == "unavailable_feed"
        assert report.errors[0].error_type == "TransientNewsFeedError"
        rows = session.scalars(select(NewsArticleRevision)).all()
        assert len(rows) == 1
        assert rows[0].article_key.startswith("healthy_after_retry_exhaustion:")
    engine.dispose()


def test_runner_fetches_every_feed_before_first_database_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.agents.agent_03_news_collector.runner as runner_module

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            _config("first_feed", "first.example.test"),
            _config("second_feed", "second.example.test"),
        )
    )
    order: list[str] = []

    with Session(engine) as session:
        original_persist = runner_module.persist_articles

        def observe_persist(session, source, articles):
            order.append(f"persist:{source.source_key}")
            return original_persist(session, source, articles)

        def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
            assert not session.in_transaction(), "feed fetch must precede all DB transactions"
            key = "first_feed" if "first.example.test" in url else "second_feed"
            order.append(f"fetch:{key}")
            return _rss()

        monkeypatch.setattr(runner_module, "persist_articles", observe_persist)
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
        )
        session.commit()

        assert order == [
            "fetch:first_feed",
            "fetch:second_feed",
            "persist:first_feed",
            "persist:second_feed",
        ]
        assert (report.attempted, report.succeeded, report.failed) == (2, 2, 0)
        assert len(session.scalars(select(NewsArticleRevision)).all()) == 2

    engine.dispose()


def test_runner_rejects_preexisting_transaction_before_network_io() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry((_config("active_tx", "active.example.test"),))
    fetch_calls = 0

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        nonlocal fetch_calls
        fetch_calls += 1
        return _rss()

    with Session(engine) as session:
        session.scalar(select(NewsArticleRevision).limit(1))
        assert session.in_transaction()
        with pytest.raises(RuntimeError, match="no active transaction"):
            NewsCollectorRunner(session, registry).collect_all(fetcher=fetcher)
        assert fetch_calls == 0

    engine.dispose()


def test_runner_uses_strictest_interval_for_feeds_sharing_a_host() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            NewsSourceConfig(
                source_key="slow_policy",
                provider="slow_policy",
                feed_url="https://shared.example.test/rss.xml",
                allowed_hosts=("shared.example.test",),
                terms_reference="https://shared.example.test/terms",
                min_interval_seconds=5.0,
            ),
            NewsSourceConfig(
                source_key="fast_policy",
                provider="fast_policy",
                feed_url="https://shared.example.test/other.xml",
                allowed_hosts=("shared.example.test",),
                terms_reference="https://shared.example.test/terms",
                min_interval_seconds=1.0,
            ),
        )
    )
    clock = [0.0]
    delays: list[float] = []

    def sleep(delay: float) -> None:
        delays.append(delay)
        clock[0] += delay

    with Session(engine) as session:
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=lambda url, timeout, limit, hosts: _rss(),
            retry_attempts=0,
            sleep_fn=sleep,
            monotonic_fn=lambda: clock[0],
        )
        session.commit()

        assert report.succeeded == 2
        assert delays == [5.0]

    engine.dispose()


def test_long_retry_after_is_deferred_without_early_retry() -> None:
    from app.agents.agent_03_news_collector.service import TransientNewsFeedError

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    registry = NewsSourceRegistry(
        (
            _config("deferred_feed", "deferred.example.test"),
            _config("healthy_after_defer", "healthy.example.test"),
        )
    )
    calls: dict[str, int] = {}
    delays: list[float] = []

    def fetcher(url: str, timeout: float, limit: int, hosts: tuple[str, ...]) -> bytes:
        key = "deferred" if "deferred.example.test" in url else "healthy"
        calls[key] = calls.get(key, 0) + 1
        if key == "deferred":
            raise TransientNewsFeedError(
                "upstream requested a long wait",
                retry_after_seconds=90.0,
            )
        return _rss()

    with Session(engine) as session:
        report = NewsCollectorRunner(session, registry).collect_all(
            ingested_at_utc=datetime(2026, 12, 24, 0, 5, tzinfo=UTC),
            fetcher=fetcher,
            retry_attempts=2,
            retry_backoff_seconds=0.25,
            sleep_fn=delays.append,
        )
        session.commit()

        assert calls == {"deferred": 1, "healthy": 1}
        assert delays == []
        assert (report.attempted, report.succeeded, report.failed) == (2, 1, 1)
        assert report.errors[0].source_key == "deferred_feed"

    engine.dispose()
