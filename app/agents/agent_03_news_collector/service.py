"""Transactional persistence orchestration for RSS/Atom news collection."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.agent_03_news_collector.rss import (
    CollectedNewsArticle,
    NewsSourceConfig,
    parse_feed,
)
from app.data.models import NewsArticleRevision, NewsSource
from app.data.repositories import DuplicateRecord, NewsRepository


@dataclass(frozen=True, slots=True)
class NewsIngestionReport:
    source_key: str
    parsed: int
    inserted: int
    unchanged: int
    revisions: int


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
    if not config.source_key.strip() or len(config.source_key) > 128:
        raise ValueError("source_key must contain 1..128 characters")
    if not config.provider.strip() or len(config.provider) > 128:
        raise ValueError("provider must contain 1..128 characters")

    source = session.scalar(select(NewsSource).where(NewsSource.source_key == config.source_key))
    if source is None:
        source = NewsSource(
            source_key=config.source_key,
            provider=config.provider,
            terms_reference=config.terms_reference,
            reliability_metadata={},
        )
        session.add(source)
        session.flush()
    else:
        source.provider = config.provider
        source.terms_reference = config.terms_reference

    inserted = unchanged = revisions = 0
    repository = NewsRepository(session)
    for article in articles:
        latest = session.scalar(
            select(NewsArticleRevision)
            .where(NewsArticleRevision.article_key == article.article_key)
            .order_by(NewsArticleRevision.revision_no.desc())
            .limit(1)
        )
        if latest is not None and latest.content_hash == article.content_hash:
            unchanged += 1
            continue
        revision_no = 1 if latest is None else latest.revision_no + 1
        content = json.dumps(
            {"title": article.title, "summary": article.summary},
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
        except DuplicateRecord:
            # A concurrent worker already appended this exact revision.
            unchanged += 1
            continue
        inserted += 1
        revisions += int(revision_no > 1)

    return NewsIngestionReport(
        source_key=config.source_key,
        parsed=len(articles),
        inserted=inserted,
        unchanged=unchanged,
        revisions=revisions,
    )
