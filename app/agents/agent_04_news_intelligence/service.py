"""Point-in-time news analysis and append-only assessment persistence."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.agent_04_news_intelligence.analysis import (
    NewsIntelligence,
    NewsIntelligenceAnalyzer,
    source_metadata_sha256,
)
from app.data.models import NewsArticleRevision, NewsAssessment, NewsSource
from app.data.point_in_time import PointInTimeDataService
from app.domain.contracts import NewsArticleContent, NewsArticleContentV2


@dataclass(frozen=True, slots=True)
class PersistedNewsAssessment:
    article_revision_id: int
    assessment: NewsIntelligence
    reused_existing: bool


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class NewsIntelligenceService:
    """Analyze only news revisions visible at the requested point in time."""

    def __init__(self, session: Session, analyzer: NewsIntelligenceAnalyzer) -> None:
        self._session = session
        self._analyzer = analyzer

    def analyze_available(
        self,
        *,
        as_of_utc: datetime,
        article_keys: list[str] | None = None,
    ) -> tuple[PersistedNewsAssessment, ...]:
        if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
            raise ValueError("as_of_utc must be UTC-aware")
        revisions = PointInTimeDataService(self._session).news_articles(
            as_of_utc=as_of_utc, article_keys=article_keys
        )
        results: list[PersistedNewsAssessment] = []
        for revision in revisions:
            if revision.status != "active" or not revision.content_reference:
                continue

            # Serialize assessment creation per immutable article revision.
            # Under PostgreSQL READ COMMITTED, a concurrent worker waits here,
            # then observes the first worker's committed assessment in the
            # cache lookup below instead of issuing a duplicate model request.
            locked_revision = self._session.scalar(
                select(NewsArticleRevision)
                .where(NewsArticleRevision.id == revision.id)
                .with_for_update()
            )
            if locked_revision is None:
                continue
            content_reference = locked_revision.content_reference
            if not isinstance(content_reference, str) or not content_reference:
                continue
            revision = locked_revision

            source = self._session.get(NewsSource, revision.source_id)
            raw_metadata = (
                source.reliability_metadata
                if source is not None and isinstance(source.reliability_metadata, dict)
                else {}
            )
            legacy_source_context: dict[str, Any] = {
                "source_key": source.source_key if source is not None else "unknown",
                "provider": source.provider if source is not None else "unknown",
                "terms_reference": source.terms_reference if source is not None else "",
                "source_kind": raw_metadata.get("source_kind", "news"),
                "access_mode": raw_metadata.get("access_mode", "unknown"),
                "trust_basis": raw_metadata.get("trust_basis", "unrated"),
                "reliability_calibration": raw_metadata.get(
                    "reliability_calibration", "uncalibrated"
                ),
            }
            # Verify immutable article content before considering any cache hit.
            # Otherwise a tampered content_reference could be hidden indefinitely
            # by an assessment created before the tampering occurred.
            try:
                content: Any = json.loads(content_reference)
            except (TypeError, json.JSONDecodeError) as exc:
                raise ValueError("stored news content is not valid JSON") from exc
            if not isinstance(content, dict):
                raise ValueError("stored news content must be an object")
            schema_version = content.get("schema_version", "1.0")
            if schema_version == "1.0":
                try:
                    article_content = NewsArticleContent.model_validate(content)
                except ValidationError as exc:
                    raise ValueError(
                        "stored news content does not match the supported schema version"
                    ) from exc
                if (
                    article_content.article_key is not None
                    and article_content.article_key != revision.article_key
                ) or (
                    article_content.revision_no is not None
                    and article_content.revision_no != revision.revision_no
                ):
                    raise ValueError("stored news content identity does not match article revision")
                title = article_content.title
                summary = article_content.summary
                stored_content_hash = hashlib.sha256(f"{title}\n{summary}".encode()).hexdigest()
                source_context = legacy_source_context
            elif schema_version == "2.0":
                try:
                    article_content_v2 = NewsArticleContentV2.model_validate(content)
                except ValidationError as exc:
                    raise ValueError(
                        "stored news content does not match the supported schema version"
                    ) from exc
                if (
                    article_content_v2.article_key != revision.article_key
                    or article_content_v2.revision_no != revision.revision_no
                ):
                    raise ValueError("stored news content identity does not match article revision")
                if (
                    article_content_v2.url != revision.url
                    or article_content_v2.language != revision.language
                    or article_content_v2.published_at_utc != _utc(revision.published_at_utc)
                ):
                    raise ValueError("stored news metadata does not match article revision")
                if (
                    article_content_v2.source_context.source_key
                    != revision.article_key.split(":", maxsplit=1)[0]
                ):
                    raise ValueError("stored news source context does not match article identity")
                title = article_content_v2.title
                summary = article_content_v2.summary
                stored_content_hash = article_content_v2.content_sha256
                source_context = article_content_v2.source_context.model_dump(mode="json")
            else:
                raise ValueError("stored news content does not match the supported schema version")
            if stored_content_hash != revision.content_hash:
                raise ValueError("stored news content hash does not match article revision")

            metadata_hash = source_metadata_sha256(source_context)
            existing = self._session.scalar(
                select(NewsAssessment)
                .where(
                    NewsAssessment.article_revision_id == revision.id,
                    NewsAssessment.model_version == self._analyzer.model_version,
                )
                .order_by(NewsAssessment.created_at_utc.desc(), NewsAssessment.id.desc())
                .limit(1)
            )
            assessment = None
            if (
                existing is not None
                and isinstance(existing.assessment, dict)
                and existing.assessment.get("schema_version") == "1.1"
            ):
                try:
                    assessment = NewsIntelligence.model_validate(existing.assessment)
                except ValidationError:
                    assessment = None
            if assessment is not None:
                evidence_is_valid = bool(assessment.evidence_spans) and all(
                    span.strip() and span in summary for span in assessment.evidence_spans
                )
                cacheable = (
                    assessment.analysis_status == "analyzed" and evidence_is_valid
                ) or assessment.abstention_reason == "llm_disabled"
                if cacheable and assessment.source_metadata_sha256 == metadata_hash:
                    results.append(PersistedNewsAssessment(revision.id, assessment, True))
                    continue

            assessed_at = max(as_of_utc, _utc(revision.ingested_at_utc))
            assessment = self._analyzer.analyze(
                article_key=revision.article_key,
                title=title,
                text=summary,
                assessed_at_utc=assessed_at,
                source_context=source_context,
            )
            self._session.add(
                NewsAssessment(
                    article_revision_id=revision.id,
                    model_version=assessment.model_version,
                    assessment=assessment.model_dump(mode="json"),
                    created_at_utc=assessed_at,
                )
            )
            self._session.flush()
            results.append(PersistedNewsAssessment(revision.id, assessment, False))
        return tuple(results)
