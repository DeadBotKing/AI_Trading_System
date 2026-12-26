"""Free, bounded web search adapter for evidence collection.

Search results are captured as snippets only; this module does not fetch arbitrary result URLs.
"""

from __future__ import annotations

import hashlib
import ipaddress
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, Protocol
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field

from app.agents.agent_09_research_learning.generator import ResearchEvidence


class WebResearchError(RuntimeError):
    """Raised when bounded public web search cannot safely complete."""


class SupervisorResearchFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim: str = Field(min_length=1, max_length=1600)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=10)
    confidence: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))


class SupervisorTeachingRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    target_agent: str = Field(pattern=r"^(agent_0[1-9]|agent_10|master_supervisor|system)$")
    lesson: str = Field(min_length=1, max_length=1600)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=10)
    required_tests: tuple[str, ...] = Field(min_length=1, max_length=8)
    expected_effect: str = Field(min_length=1, max_length=1000)
    requires_human_approval: Literal[True] = True


class SupervisorResearchBrief(BaseModel):
    """Evidence-cited synthesis that can teach agents without changing them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    summary: str = Field(min_length=1, max_length=4000)
    findings: tuple[SupervisorResearchFinding, ...] = Field(default=(), max_length=12)
    teaching_notes: tuple[str, ...] = Field(default=(), max_length=16)
    recommendations: tuple[SupervisorTeachingRecommendation, ...] = Field(
        default=(), max_length=12
    )
    missing_evidence: tuple[str, ...] = Field(default=(), max_length=12)
    confidence: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))


class WebResearchProvider(Protocol):
    """Read-only web evidence search contract used by the Master Supervisor."""

    def search(
        self,
        query: str,
        *,
        now_utc: datetime,
        max_results: int = 5,
    ) -> tuple[ResearchEvidence, ...]: ...


class _DuckDuckGoResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[tuple[str, str, str]] = []
        self._href: str | None = None
        self._title: list[str] = []
        self._snippet: list[str] = []
        self._capture: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        if tag == "a" and "result__a" in classes:
            self._href = attributes.get("href")
            self._title = []
            self._snippet = []
            self._capture = "title"
        elif tag == "a" and "result__snippet" in classes and self._href is not None:
            self._capture = "snippet"

    def handle_data(self, data: str) -> None:
        if self._capture == "title":
            self._title.append(data)
        elif self._capture == "snippet":
            self._snippet.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a":
            return
        if self._capture == "title":
            self._capture = None
        elif self._capture == "snippet":
            title = " ".join(" ".join(self._title).split())
            snippet = " ".join(" ".join(self._snippet).split())
            if self._href and title and snippet:
                self.results.append((self._href, title, snippet))
            self._href = None
            self._title = []
            self._snippet = []
            self._capture = None


class DuckDuckGoHtmlResearchProvider:
    """Search DuckDuckGo's public HTML endpoint without API keys or extra packages."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        max_response_bytes: int = 1_000_000,
        opener: Callable[..., Any] = urlopen,
    ) -> None:
        if not 1 <= timeout_seconds <= 60:
            raise ValueError("timeout_seconds must be between 1 and 60")
        if not 10_000 <= max_response_bytes <= 2_000_000:
            raise ValueError("max_response_bytes must be between 10000 and 2000000")
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._opener = opener

    @staticmethod
    def _canonical_result_url(href: str) -> str | None:
        candidate = urljoin("https://html.duckduckgo.com/", href)
        parsed = urlsplit(candidate)
        if parsed.scheme != "https" or parsed.hostname is None:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        if parsed.hostname.lower().endswith("duckduckgo.com"):
            if parsed.path != "/l/":
                return None
            target = parse_qs(parsed.query).get("uddg", [None])[0]
            if not target:
                return None
            candidate = target
            parsed = urlsplit(candidate)
        if parsed.scheme != "https" or parsed.hostname is None:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        host = parsed.hostname.lower()
        if host in {"localhost", "localhost.localdomain"}:
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return None
        if host.endswith("duckduckgo.com"):
            return None
        return candidate

    def search(
        self,
        query: str,
        *,
        now_utc: datetime,
        max_results: int = 5,
    ) -> tuple[ResearchEvidence, ...]:
        """Return verified HTTPS source snippets; no result page is fetched."""
        if not isinstance(query, str) or not query.strip() or len(query.strip()) > 256:
            raise ValueError("query must contain between 1 and 256 characters")
        if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
            raise ValueError("now_utc must be timezone-aware UTC")
        if not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10")

        search_url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query.strip()})
        request = Request(
            search_url,
            headers={"User-Agent": "AITradingSystemResearch/1.0 (+local research agent)"},
        )
        try:
            with self._opener(request, timeout=self._timeout_seconds) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise WebResearchError(f"web search returned HTTP status {status}")
                body = response.read(self._max_response_bytes + 1)
        except (URLError, TimeoutError, OSError) as exc:
            raise WebResearchError("public web search request failed") from exc
        if len(body) > self._max_response_bytes:
            raise WebResearchError("web search response exceeded the configured size limit")

        parser = _DuckDuckGoResultParser()
        parser.feed(body.decode("utf-8", errors="replace"))
        evidence: list[ResearchEvidence] = []
        seen_urls: set[str] = set()
        for href, title, snippet in parser.results:
            source_url = self._canonical_result_url(href)
            if source_url is None or source_url in seen_urls:
                continue
            seen_urls.add(source_url)
            excerpt = snippet[:20_000]
            evidence.append(
                ResearchEvidence(
                    source_url=source_url,
                    title=title[:300],
                    text=excerpt,
                    captured_at_utc=now_utc.astimezone(UTC),
                    content_sha256=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
                )
            )
            if len(evidence) >= max_results:
                break
        return tuple(evidence)
