from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from urllib.error import URLError
from typing import Any

import pytest

from app.agent_workspace.web_research import (
    DuckDuckGoHtmlResearchProvider,
    WebResearchError,
)


NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


class FakeResponse:
    def __init__(self, body: bytes, *, status: int = 200) -> None:
        self.body = body
        self.status = status

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body[:size]


def _html() -> bytes:
    return b"""
    <div class="result">
      <a class="result__a" href="https://example.com/research">Forecast Research</a>
      <a class="result__snippet">A useful evidence excerpt for model calibration.</a>
    </div>
    <div class="result">
      <a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fpaper">
        Academic Paper
      </a>
      <a class="result__snippet">A second source with an encoded redirect.</a>
    </div>
    <div class="result">
      <a class="result__a" href="http://insecure.example.net/page">Insecure Source</a>
      <a class="result__snippet">This must be discarded.</a>
    </div>
    <div class="result">
      <a class="result__a" href="https://example.com/research">Duplicate Source</a>
      <a class="result__snippet">Duplicate result must not be emitted.</a>
    </div>
    """


def test_duckduckgo_provider_returns_deduplicated_https_evidence_with_hashes() -> None:
    def opener(request: Any, *, timeout: float) -> FakeResponse:
        assert request.full_url.startswith("https://html.duckduckgo.com/html/?")
        assert timeout == 10.0
        return FakeResponse(_html())

    provider = DuckDuckGoHtmlResearchProvider(opener=opener)
    evidence = provider.search("forecast calibration", now_utc=NOW, max_results=5)

    assert len(evidence) == 2
    assert evidence[0].source_url == "https://example.com/research"
    assert evidence[0].title == "Forecast Research"
    assert evidence[0].text == "A useful evidence excerpt for model calibration."
    assert evidence[0].captured_at_utc == NOW
    assert evidence[0].content_sha256 == hashlib.sha256(evidence[0].text.encode()).hexdigest()
    assert evidence[1].source_url == "https://example.org/paper"


def test_duckduckgo_provider_obeys_result_limit() -> None:
    provider = DuckDuckGoHtmlResearchProvider(
        opener=lambda *_args, **_kwargs: FakeResponse(_html())
    )

    evidence = provider.search("forex risk controls", now_utc=NOW, max_results=1)

    assert len(evidence) == 1


@pytest.mark.parametrize(
    ("query", "now_utc", "max_results"),
    [
        (" ", NOW, 5),
        ("valid", datetime(2026, 12, 24, 10, 0), 5),
        ("valid", NOW, 0),
        ("x" * 257, NOW, 5),
    ],
)
def test_duckduckgo_provider_rejects_invalid_search_arguments(
    query: str,
    now_utc: datetime,
    max_results: int,
) -> None:
    provider = DuckDuckGoHtmlResearchProvider(
        opener=lambda *_args, **_kwargs: FakeResponse(_html())
    )

    with pytest.raises(ValueError):
        provider.search(query, now_utc=now_utc, max_results=max_results)


def test_duckduckgo_provider_rejects_oversized_response() -> None:
    provider = DuckDuckGoHtmlResearchProvider(
        max_response_bytes=10_000,
        opener=lambda *_args, **_kwargs: FakeResponse(b"x" * 10_001),
    )

    with pytest.raises(WebResearchError, match="size limit"):
        provider.search("query", now_utc=NOW)


def test_duckduckgo_provider_rejects_http_error_status() -> None:
    provider = DuckDuckGoHtmlResearchProvider(
        opener=lambda *_args, **_kwargs: FakeResponse(b"", status=503)
    )

    with pytest.raises(WebResearchError, match="HTTP status 503"):
        provider.search("query", now_utc=NOW)


def test_duckduckgo_provider_wraps_network_errors() -> None:
    def opener(*_args: Any, **_kwargs: Any) -> FakeResponse:
        raise URLError("network unavailable")

    provider = DuckDuckGoHtmlResearchProvider(opener=opener)

    with pytest.raises(WebResearchError, match="request failed"):
        provider.search("query", now_utc=NOW)
