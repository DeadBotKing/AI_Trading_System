"""Transactional persistence orchestration for RSS/Atom news collection."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.rss import (
    CollectedNewsArticle,
    NewsSourceConfig,
    parse_feed,
)
from app.data.models import NewsArticleRevision, NewsSource
from app.data.repositories import DuplicateRecord, NewsRepository
from app.domain.contracts import NewsArticleContentV2, NewsSourceProvenance


@dataclass(frozen=True, slots=True)
class NewsIngestionReport:
    source_key: str
    parsed: int
    inserted: int
    unchanged: int
    revisions: int


class TransientNewsFeedError(RuntimeError):
    """A network failure or retryable HTTP response while retrieving a feed."""


class _AllowlistedRedirectHandler(HTTPRedirectHandler):
    def __init__(self, allowed_hosts: tuple[str, ...]) -> None:
        super().__init__()
        self._allowed_hosts = {host.lower() for host in allowed_hosts}

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Request | None:
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname is None:
            raise ValueError("news feed redirects must remain on HTTPS")
        if parsed.hostname.lower() not in self._allowed_hosts:
            raise ValueError("news feed redirect host is not allowlisted")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _is_retryable_http_status(code: int) -> bool:
    return code in {408, 425, 429} or 500 <= code <= 599


def fetch_feed_payload(
    config: NewsSourceConfig,
    *,
    timeout_seconds: float = 15.0,
    max_bytes: int = 2_000_000,
    fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
) -> bytes:
    """Fetch one allowlisted HTTPS feed with bounded time and response size.

    A custom fetcher is injectable for deterministic tests; production defaults
    to urllib with redirect-host validation and no third-party dependency.
    """
    if not config.enabled:
        raise ValueError("news source is disabled for automated collection")
    if config.access_mode != "rss":
        raise ValueError("news source is not approved for automated RSS collection")
    parsed = urlparse(config.feed_url)
    allowed_hosts = tuple(host.lower() for host in config.allowed_hosts)
    if parsed.scheme != "https" or parsed.hostname is None:
        raise ValueError("news feeds must use HTTPS")
    if parsed.hostname.lower() not in allowed_hosts:
        raise ValueError("feed host is not allowlisted")
    if not 0 < timeout_seconds <= 120:
        raise ValueError("timeout_seconds must be in (0, 120]")
    if not 1 <= max_bytes <= 10_000_000:
        raise ValueError("max_bytes must be between 1 and 10000000")
    if fetcher is not None:
        try:
            payload = fetcher(config.feed_url, timeout_seconds, max_bytes, allowed_hosts)
        except (URLError, TimeoutError, OSError) as exc:
            raise TransientNewsFeedError(f"news feed request failed: {exc}") from exc
    else:
        request = Request(
            config.feed_url,
            headers={
                "User-Agent": "AITradingSystem-NewsCollector/1.0",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
            },
        )
        opener = build_opener(_AllowlistedRedirectHandler(allowed_hosts))
        try:
            with opener.open(request, timeout=timeout_seconds) as response:
                payload = response.read(max_bytes + 1)
        except HTTPError as exc:
            if _is_retryable_http_status(exc.code):
                raise TransientNewsFeedError(
                    f"news feed returned retryable HTTP status {exc.code}"
                ) from exc
            raise ValueError(f"news feed returned HTTP status {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise TransientNewsFeedError(f"news feed request failed: {exc}") from exc
    if not isinstance(payload, bytes):
        raise ValueError("news feed fetcher must return bytes")
    if len(payload) > max_bytes:
        raise ValueError("news feed response exceeds configured size limit")
    return payload


def collect_feed(
    session: Session,
    config: NewsSourceConfig,
    *,
    ingested_at_utc: datetime | None = None,
    timeout_seconds: float = 15.0,
    max_bytes: int = 2_000_000,
    fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
) -> NewsIngestionReport:
    """Fetch, parse and append a single configured feed snapshot."""
    payload = fetch_feed_payload(
        config,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        fetcher=fetcher,
    )
    return ingest_feed(session, config, payload, ingested_at_utc=ingested_at_utc)


def ingest_feed(
    session: Session,
    config: NewsSourceConfig,
    payload: bytes,
    *,
    ingested_at_utc: datetime | None = None,
) -> NewsIngestionReport:
    """Parse and append a feed snapshot; the caller owns commit/rollback."""
    articles = parse_feed(config, payload, ingested_at_utc=ingested_at_utc)
    if not config.enabled:
        return NewsIngestionReport(config.source_key, 0, 0, 0, 0)
    return persist_articles(session, config, articles)


def persist_articles(
    session: Session,
    config: NewsSourceConfig,
    articles: tuple[CollectedNewsArticle, ...],
) -> NewsIngestionReport:
    """Persist already validated articles; the caller owns transaction scope.

    Parsing is intentionally separate so batch runners can classify malformed
    source payloads without accidentally swallowing database/programming errors.
    """
    if not config.source_key.strip() or len(config.source_key) > 128:
        raise ValueError("source_key must contain 1..128 characters")
    if not config.provider.strip() or len(config.provider) > 128:
        raise ValueError("provider must contain 1..128 characters")

    expected_source_context = NewsSourceProvenance(
        source_key=config.source_key,
        provider=config.provider,
        terms_reference=config.terms_reference,
        source_kind=config.source_kind,
        access_mode=config.access_mode,
        trust_basis=config.trust_basis,
        reliability_calibration="uncalibrated",
    )
    for article in articles:
        if (
            article.source_key != config.source_key
            or article.provider != config.provider
            or article.source_context != expected_source_context
        ):
            raise ValueError(
                "collected article source provenance does not match its registry config"
            )
        candidate = NewsArticleContentV2(
            article_key=article.article_key,
            revision_no=1,
            title=article.title,
            summary=article.summary,
            url=article.url,
            language=article.language,
            published_at_utc=article.published_at_utc,
            source_context=article.source_context,
        )
        if candidate.content_sha256 != article.content_hash:
            raise ValueError("collected article content hash does not match its v2 contract")

    source_metadata = {
        "source_kind": config.source_kind,
        "access_mode": config.access_mode,
        "trust_basis": config.trust_basis,
        "reliability_calibration": "uncalibrated",
    }
    source = session.scalar(select(NewsSource).where(NewsSource.source_key == config.source_key))
    if source is None:
        source = NewsSource(
            source_key=config.source_key,
            provider=config.provider,
            terms_reference=config.terms_reference,
            reliability_metadata=source_metadata,
        )
        session.add(source)
        session.flush()
    else:
        source.provider = config.provider
        source.terms_reference = config.terms_reference
        source.reliability_metadata = source_metadata

    inserted = unchanged = revisions = 0
    repository = NewsRepository(session)
    for article in articles:
        for attempt in range(5):
            latest = session.scalar(
                select(NewsArticleRevision)
                .where(NewsArticleRevision.article_key == article.article_key)
                .order_by(NewsArticleRevision.revision_no.desc())
                .limit(1)
            )
            if latest is not None and latest.content_hash == article.content_hash:
                unchanged += 1
                break
            if latest is not None:
                latest_ingested_at = latest.ingested_at_utc
                if latest_ingested_at.tzinfo is None:
                    latest_ingested_at = latest_ingested_at.replace(tzinfo=UTC)
                else:
                    latest_ingested_at = latest_ingested_at.astimezone(UTC)
                if article.ingested_at_utc < latest_ingested_at:
                    raise RuntimeError(
                        "out-of-order news revision arrived after a newer revision was persisted"
                    )
            revision_no = 1 if latest is None else latest.revision_no + 1
            content_payload = NewsArticleContentV2(
                article_key=article.article_key,
                revision_no=revision_no,
                title=article.title,
                summary=article.summary,
                url=article.url,
                language=article.language,
                published_at_utc=article.published_at_utc,
                source_context=article.source_context,
            ).model_dump(mode="json")
            content = json.dumps(
                content_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            row = NewsArticleRevision(
                article_key=article.article_key,
                revision_no=revision_no,
                source_id=source.id,
                published_at_utc=article.published_at_utc,
                ingested_at_utc=article.ingested_at_utc,
                corrected_at_utc=article.ingested_at_utc if revision_no > 1 else None,
                language=article.language,
                url=article.url,
                content_hash=article.content_hash,
                status="active",
                content_reference=content,
            )
            try:
                repository.append_revision(row)
            except DuplicateRecord as exc:
                # A concurrent worker may have appended either this exact
                # content or a different correction at the same revision number.
                # Re-read the winner; never misreport a distinct correction as unchanged.
                concurrent = session.scalar(
                    select(NewsArticleRevision)
                    .where(NewsArticleRevision.article_key == article.article_key)
                    .order_by(NewsArticleRevision.revision_no.desc())
                    .limit(1)
                )
                if concurrent is not None and concurrent.content_hash == article.content_hash:
                    unchanged += 1
                    break
                if concurrent is not None:
                    concurrent_ingested_at = concurrent.ingested_at_utc
                    if concurrent_ingested_at.tzinfo is None:
                        concurrent_ingested_at = concurrent_ingested_at.replace(tzinfo=UTC)
                    else:
                        concurrent_ingested_at = concurrent_ingested_at.astimezone(UTC)
                    if article.ingested_at_utc < concurrent_ingested_at:
                        raise RuntimeError(
                            "out-of-order concurrent news revision cannot be appended safely"
                        ) from exc
                if attempt == 4:
                    raise RuntimeError(
                        "concurrent news revision conflicts exceeded the bounded retry limit"
                    ) from exc
                continue
            inserted += 1
            revisions += int(revision_no > 1)
            break
        else:
            raise RuntimeError("news revision persistence exhausted its retry budget")
    return NewsIngestionReport(
        source_key=config.source_key,
        parsed=len(articles),
        inserted=inserted,
        unchanged=unchanged,
        revisions=revisions,
    )
