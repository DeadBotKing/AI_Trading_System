"""Allowlisted RSS/Atom parsing boundary for Agent 3."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse


class NewsFeedError(ValueError):
    """A feed or article failed validation."""


@dataclass(frozen=True, slots=True)
class NewsSourceConfig:
    source_key: str
    provider: str
    feed_url: str
    allowed_hosts: tuple[str, ...]
    terms_reference: str
    enabled: bool = True
    access_mode: str = "rss"
    source_kind: str = "news"
    trust_basis: str = "unrated"


@dataclass(frozen=True, slots=True)
class CollectedNewsArticle:
    article_key: str
    source_key: str
    provider: str
    title: str
    summary: str
    url: str | None
    language: str | None
    published_at_utc: datetime
    ingested_at_utc: datetime
    content_hash: str


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise NewsFeedError("publication timestamp must include a timezone")
    return value.astimezone(UTC)


def _text(element: ET.Element, *names: str) -> str:
    for name in names:
        node = element.find(name)
        if node is not None and node.text:
            return node.text.strip()
    return ""


def _publication_time(value: str) -> datetime:
    if not value:
        raise NewsFeedError("feed item has no publication timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError) as exc:
            raise NewsFeedError("feed item has an invalid publication timestamp") from exc
    return _utc(parsed)


def parse_feed(
    config: NewsSourceConfig,
    payload: bytes,
    *,
    ingested_at_utc: datetime | None = None,
) -> tuple[CollectedNewsArticle, ...]:
    """Parse RSS 2.0 or Atom without fetching URLs or executing external entities."""
    if not config.enabled:
        return ()
    if config.access_mode != "rss":
        raise NewsFeedError("source is not approved for automated RSS ingestion")
    if not config.source_key.strip() or not config.provider.strip():
        raise NewsFeedError("source identity and provider are required")
    parsed_url = urlparse(config.feed_url)
    allowed = {host.lower() for host in config.allowed_hosts}
    if parsed_url.scheme != "https" or not parsed_url.hostname:
        raise NewsFeedError("news feeds must use HTTPS")
    if parsed_url.hostname.lower() not in allowed:
        raise NewsFeedError("feed host is not allowlisted")
    if not config.terms_reference.strip():
        raise NewsFeedError("source terms reference is required")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise NewsFeedError("feed XML is invalid") from exc

    ingested = _utc(ingested_at_utc or datetime.now(UTC))
    atom = root.tag.endswith("feed")
    entries = root.findall("{*}entry") if atom else root.findall("./channel/item")
    articles: list[CollectedNewsArticle] = []
    for item in entries:
        title = _text(item, "{*}title", "title")
        summary = _text(item, "{*}summary", "{*}description", "description")
        published = _text(item, "{*}published", "{*}updated", "pubDate", "date")
        published_at = _publication_time(published)
        if published_at > ingested:
            raise NewsFeedError("publication timestamp is later than ingestion time")
        link_node = item.find("{*}link")
        url = None
        if link_node is not None:
            raw_url = link_node.attrib.get("href") or link_node.text or ""
            url = raw_url.strip() or None
        if url:
            article_url = urlparse(url)
            if article_url.scheme != "https" or article_url.hostname is None:
                raise NewsFeedError("article links must use an absolute HTTPS URL")
        language = item.attrib.get("{http://www.w3.org/XML/1998/namespace}lang")
        stable_identity = _text(item, "{*}id", "id", "guid")
        identity = (stable_identity or url or title).strip()
        if not identity or not title:
            raise NewsFeedError("feed item requires a title and stable identity")
        # Persist and hash the exact same normalized summary. Agent 4 verifies
        # the immutable stored title/summary pair before analysis or cache reuse.
        normalized_summary = re.sub(r"\s+", " ", summary)
        digest = hashlib.sha256(
            (title + "\n" + normalized_summary).encode("utf-8")
        ).hexdigest()
        key_digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        key = f"{config.source_key}:{key_digest}"
        articles.append(
            CollectedNewsArticle(
                article_key=key,
                source_key=config.source_key,
                provider=config.provider,
                title=title,
                summary=normalized_summary,
                url=url,
                language=language,
                published_at_utc=published_at,
                ingested_at_utc=ingested,
                content_hash=digest,
            )
        )
    return tuple(articles)
