"""Validated TOML registry for approved news and macro feeds."""

from __future__ import annotations

import math
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from app.agents.agent_03_news_collector.rss import NewsSourceConfig


class NewsSourceRegistry:
    """Load, validate and expose explicitly approved news feed configurations."""

    def __init__(self, sources: tuple[NewsSourceConfig, ...]) -> None:
        by_key: dict[str, NewsSourceConfig] = {}
        for source in sources:
            self._validate(source)
            if source.source_key in by_key:
                raise ValueError(f"duplicate news source key: {source.source_key}")
            by_key[source.source_key] = source
        if not by_key:
            raise ValueError("news source registry must contain at least one source")
        self._by_key = by_key

    @staticmethod
    def _validate(source: NewsSourceConfig) -> None:
        if not source.source_key.strip() or len(source.source_key) > 128:
            raise ValueError("source_key must contain 1..128 characters")
        if not source.provider.strip() or len(source.provider) > 128:
            raise ValueError("provider must contain 1..128 characters")
        if not isinstance(source.enabled, bool):
            raise ValueError(f"enabled must be a boolean for {source.source_key}")
        if not source.terms_reference.strip():
            raise ValueError(f"terms reference is required for {source.source_key}")
        terms = urlsplit(source.terms_reference)
        try:
            terms_port = terms.port
        except ValueError as exc:
            raise ValueError(f"terms reference is invalid for {source.source_key}") from exc
        if (
            terms.scheme.lower() != "https"
            or terms.hostname is None
            or terms.username is not None
            or terms.password is not None
            or (terms_port is not None and terms_port != 443)
        ):
            raise ValueError(f"terms reference must be HTTPS for {source.source_key}")
        if not source.source_kind.strip() or len(source.source_kind) > 64:
            raise ValueError(f"source_kind is invalid for {source.source_key}")
        if source.trust_basis not in {"primary_official", "unrated"}:
            raise ValueError(f"trust_basis is not supported for {source.source_key}")
        if (
            isinstance(source.min_interval_seconds, bool)
            or not math.isfinite(source.min_interval_seconds)
            or not 0 <= source.min_interval_seconds <= 60
        ):
            raise ValueError(
                f"min_interval_seconds must be between 0 and 60 for {source.source_key}"
            )
        if source.access_mode not in {"rss", "manual_reference_only"}:
            raise ValueError(f"access_mode is not supported for {source.source_key}")
        if source.access_mode == "manual_reference_only":
            if source.enabled or source.feed_url:
                raise ValueError(
                    "manual-reference sources must be disabled and must not define a feed URL"
                )
            return
        if not source.enabled:
            return
        parsed = urlsplit(source.feed_url)
        try:
            feed_port = parsed.port
        except ValueError as exc:
            raise ValueError(f"enabled source {source.source_key} feed URL is invalid") from exc
        if (
            parsed.scheme.lower() != "https"
            or parsed.hostname is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or (feed_port is not None and feed_port != 443)
        ):
            raise ValueError(
                f"enabled source {source.source_key} requires a credential-free HTTPS feed URL"
            )
        if not source.allowed_hosts:
            raise ValueError(f"enabled source {source.source_key} requires allowed_hosts")
        try:
            feed_host = parsed.hostname.encode("idna").decode("ascii").lower().rstrip(".")
            allowed = {
                host.strip().encode("idna").decode("ascii").lower().rstrip(".")
                for host in source.allowed_hosts
            }
        except UnicodeError as exc:
            raise ValueError(
                f"enabled source {source.source_key} has an invalid host allowlist"
            ) from exc
        if not feed_host or feed_host not in allowed:
            raise ValueError(f"enabled source {source.source_key} feed host is not allowlisted")

    @classmethod
    def from_toml(cls, path: str | Path) -> NewsSourceRegistry:
        """Load a TOML file without adding a third-party parser dependency."""
        with Path(path).open("rb") as stream:
            payload = tomllib.load(stream)
        entries = payload.get("sources")
        if not isinstance(entries, list):
            raise ValueError("news source TOML must contain [[sources]] entries")
        sources: list[NewsSourceConfig] = []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError(f"news source entry {index} must be a table")
            hosts = entry.get("allowed_hosts", [])
            if not isinstance(hosts, list) or not all(
                isinstance(host, str) and host.strip() for host in hosts
            ):
                raise ValueError(f"allowed_hosts is invalid for source entry {index}")
            string_fields = (
                "source_key",
                "provider",
                "feed_url",
                "terms_reference",
                "access_mode",
                "source_kind",
                "trust_basis",
            )
            for field in string_fields:
                if field in entry and not isinstance(entry[field], str):
                    raise ValueError(f"{field} must be a string for source entry {index}")
            enabled = entry.get("enabled", True)
            if not isinstance(enabled, bool):
                raise ValueError(f"enabled must be a boolean for source entry {index}")
            min_interval = entry.get("min_interval_seconds", 1.0)
            if isinstance(min_interval, bool) or not isinstance(min_interval, (int, float)):
                raise ValueError(
                    f"min_interval_seconds must be numeric for source entry {index}"
                )
            sources.append(
                NewsSourceConfig(
                    source_key=entry.get("source_key", ""),
                    provider=entry.get("provider", ""),
                    feed_url=entry.get("feed_url", ""),
                    allowed_hosts=tuple(hosts),
                    terms_reference=entry.get("terms_reference", ""),
                    enabled=enabled,
                    access_mode=entry.get("access_mode", "rss"),
                    source_kind=entry.get("source_kind", "news"),
                    trust_basis=entry.get("trust_basis", "unrated"),
                    min_interval_seconds=float(min_interval),
                )
            )
        return cls(tuple(sources))

    @property
    def all_sources(self) -> tuple[NewsSourceConfig, ...]:
        return tuple(self._by_key.values())

    @property
    def enabled_sources(self) -> tuple[NewsSourceConfig, ...]:
        return tuple(source for source in self._by_key.values() if source.enabled)

    def get(self, source_key: str) -> NewsSourceConfig:
        try:
            return self._by_key[source_key]
        except KeyError as exc:
            raise KeyError(f"unknown news source: {source_key}") from exc
