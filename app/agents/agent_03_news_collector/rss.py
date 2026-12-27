"""Allowlisted RSS/Atom parsing boundary for Agent 3."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from app.domain.contracts import NewsArticleContentV2, NewsSourceProvenance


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
    min_interval_seconds: float = 0.0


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
    source_context: NewsSourceProvenance


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise NewsFeedError("publication timestamp must include a timezone")
    return value.astimezone(UTC)


def _normalize_https_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    try:
        port = parsed.port
    except ValueError as exc:
        raise NewsFeedError("URL contains an invalid port") from exc
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or (port is not None and port != 443)
    ):
        raise NewsFeedError("URL must be absolute HTTPS without credentials or fragment")
    try:
        hostname = parsed.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as exc:
        raise NewsFeedError("URL host is invalid") from exc
    if not hostname:
        raise NewsFeedError("URL host is invalid")
    return urlunsplit(("https", hostname, parsed.path or "/", parsed.query, ""))


def _normalize_host(value: str) -> str:
    try:
        host = value.strip().encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as exc:
        raise NewsFeedError("allowlisted host is invalid") from exc
    if not host or any(character in host for character in "/:@?#"):
        raise NewsFeedError("allowlisted host is invalid")
    return host


def _text(element: ET.Element, *names: str) -> str:
    for name in names:
        node = element.find(name)
        if node is not None:
            value = "".join(node.itertext()).strip()
            if value:
                return value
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


def _article_link(item: ET.Element) -> str | None:
    """Select an Atom alternate article URL, not a feed/self/enclosure link.

    RSS item links have no rel attribute and therefore use the Atom default
    relation (alternate). When an Atom entry exposes multiple alternate
    representations, prefer a browser-renderable HTML representation.
    """
    candidates = [
        node
        for node in item.findall("{*}link")
        if node.attrib.get("rel", "alternate").strip().lower() == "alternate"
    ]
    if not candidates:
        return None

    def priority(node: ET.Element) -> int:
        media_type = node.attrib.get("type", "").split(";", maxsplit=1)[0].strip().lower()
        return 0 if media_type in {"text/html", "application/xhtml+xml"} else 1

    selected = min(enumerate(candidates), key=lambda pair: (priority(pair[1]), pair[0]))[1]
    raw_url = selected.attrib.get("href") or selected.text or ""
    return raw_url.strip() or None


def parse_feed(
    config: NewsSourceConfig,
    payload: bytes,
    *,
    ingested_at_utc: datetime | None = None,
    max_payload_bytes: int = 2_000_000,
    max_articles: int = 5_000,
) -> tuple[CollectedNewsArticle, ...]:
    """Parse RSS 2.0 or Atom without fetching URLs or executing external entities."""
    if not config.enabled:
        return ()
    if config.access_mode != "rss":
        raise NewsFeedError("source is not approved for automated RSS ingestion")
    if not isinstance(payload, bytes):
        raise NewsFeedError("feed payload must be bytes")
    if not 1 <= max_payload_bytes <= 10_000_000:
        raise NewsFeedError("feed payload size limit is invalid")
    if len(payload) > max_payload_bytes:
        raise NewsFeedError("feed payload exceeds configured size limit")
    if not 1 <= max_articles <= 50_000:
        raise NewsFeedError("feed article limit is invalid")
    # Reject UTF-16/32, whose interleaved NUL bytes can bypass the byte-level DTD scan.
    if b"\\x00" in payload:
        raise NewsFeedError("feed XML encoding is not supported")
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", payload, flags=re.IGNORECASE):
        raise NewsFeedError("DTD and entity declarations are not supported")
    if not config.source_key.strip() or not config.provider.strip():
        raise NewsFeedError("source identity and provider are required")
    canonical_feed_url = _normalize_https_url(config.feed_url)
    parsed_url = urlsplit(canonical_feed_url)
    allowed = {_normalize_host(host) for host in config.allowed_hosts}
    if parsed_url.hostname is None or parsed_url.hostname not in allowed:
        raise NewsFeedError("feed host is not allowlisted")
    if not config.terms_reference.strip():
        raise NewsFeedError("source terms reference is required")
    try:
        source_context = NewsSourceProvenance(
            source_key=config.source_key,
            provider=config.provider,
            terms_reference=config.terms_reference,
            source_kind=config.source_kind,
            access_mode=config.access_mode,
            trust_basis=config.trust_basis,
            reliability_calibration="uncalibrated",
        )
    except ValidationError as exc:
        raise NewsFeedError("source provenance does not match the supported contract") from exc
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise NewsFeedError("feed XML is invalid") from exc

    ingested = _utc(ingested_at_utc or datetime.now(UTC))
    root_name = root.tag.rsplit("}", maxsplit=1)[-1].lower()
    if root_name == "feed":
        entries = root.findall("{*}entry")
    elif root_name == "rss":
        entries = root.findall("./channel/item")
    else:
        raise NewsFeedError("unsupported feed root element")
    if len(entries) > max_articles:
        raise NewsFeedError("feed exceeds configured article count limit")
    articles: list[CollectedNewsArticle] = []
    seen_article_keys: set[str] = set()
    for item in entries:
        title = re.sub(r"\s+", " ", _text(item, "{*}title", "title")).strip()
        summary = re.sub(
            r"\s+", " ", _text(item, "{*}summary", "{*}description", "description")
        ).strip()
        published = _text(item, "{*}published", "{*}updated", "pubDate", "date")
        published_at = _publication_time(published)
        if published_at > ingested:
            raise NewsFeedError("publication timestamp is later than ingestion time")
        raw_url = _article_link(item)
        url = _normalize_https_url(raw_url) if raw_url else None
        language = item.attrib.get("{http://www.w3.org/XML/1998/namespace}lang")
        language = language.strip() if language and language.strip() else None
        stable_identity = _text(item, "{*}id", "id", "guid")
        if stable_identity.lower().startswith("https://"):
            stable_identity = _normalize_https_url(stable_identity)
        identity = (stable_identity or url or "").strip()
        if not identity or not title:
            raise NewsFeedError("feed item requires a title and stable id or absolute HTTPS link")
        key_digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        key = f"{config.source_key}:{key_digest}"
        if key in seen_article_keys:
            raise NewsFeedError("feed contains duplicate article identity")
        seen_article_keys.add(key)
        try:
            article_contract = NewsArticleContentV2(
                article_key=key,
                revision_no=1,
                title=title,
                summary=summary,
                url=url,
                language=language,
                published_at_utc=published_at,
                source_context=source_context,
            )
        except ValidationError as exc:
            raise NewsFeedError("article does not match the supported v2 contract") from exc
        articles.append(
            CollectedNewsArticle(
                article_key=key,
                source_key=config.source_key,
                provider=config.provider,
                title=title,
                summary=summary,
                url=url,
                language=language,
                published_at_utc=published_at,
                ingested_at_utc=ingested,
                content_hash=article_contract.content_sha256,
                source_context=source_context,
            )
        )
    return tuple(articles)
