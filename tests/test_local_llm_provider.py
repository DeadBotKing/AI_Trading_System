"""Tests for the OpenAI-compatible local model adapter."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import URLError

import pytest
from app.adapters.llm.openai_compatible import LocalModelError, OpenAICompatibleNewsProvider


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.read_size: int | None = None

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        self.read_size = size
        return self._payload


def test_provider_posts_to_local_chat_completions_and_parses_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float) -> _FakeResponse:
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        response = _FakeResponse(
            json.dumps({"choices": [{"message": {"content": '{"direction":"bullish"}'}}]}).encode(
                "utf-8"
            )
        )
        captured["response"] = response
        return response

    monkeypatch.setattr("app.adapters.llm.openai_compatible.urlopen", fake_urlopen)
    provider = OpenAICompatibleNewsProvider(
        base_url="http://127.0.0.1:8888/v1",
        model="local-test",
        timeout_seconds=12,
    )

    result = provider.analyze(
        title="Market update",
        text="Rates unchanged.",
        schema={},
        context={"trust_basis": "primary_official"},
    )

    assert result == {"direction": "bullish"}
    assert captured["url"] == "http://127.0.0.1:8888/v1/chat/completions"
    assert captured["timeout"] == 12
    assert captured["response"].read_size == 2_000_001
    assert captured["payload"]["model"] == "local-test"
    assert captured["payload"]["temperature"] == 0
    prompt = captured["payload"]["messages"][1]["content"]
    assert "Source metadata (not article evidence)" in prompt
    assert '"trust_basis": "primary_official"' in prompt


def test_provider_rejects_non_loopback_endpoint() -> None:
    with pytest.raises(ValueError, match="loopback"):
        OpenAICompatibleNewsProvider(
            base_url="https://api.example.com/v1",
            model="remote-model",
        )


def test_provider_rejects_hostname_that_only_starts_with_localhost() -> None:
    with pytest.raises(ValueError, match="loopback"):
        OpenAICompatibleNewsProvider(
            base_url="http://localhost.attacker.example/v1",
            model="remote-model",
        )


def test_provider_rejects_non_object_model_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: Any, timeout: float) -> _FakeResponse:
        return _FakeResponse(
            json.dumps({"choices": [{"message": {"content": '["not", "an", "object"]'}}]}).encode()
        )

    monkeypatch.setattr("app.adapters.llm.openai_compatible.urlopen", fake_urlopen)
    provider = OpenAICompatibleNewsProvider(
        base_url="http://localhost:8888/v1",
        model="local-test",
    )

    with pytest.raises(LocalModelError, match="JSON object"):
        provider.analyze(title="Title", text="Body", schema={})


def test_provider_reports_unavailable_local_endpoint_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable_urlopen(request: Any, timeout: float) -> _FakeResponse:
        raise URLError("connection refused")

    monkeypatch.setattr(
        "app.adapters.llm.openai_compatible.urlopen",
        unavailable_urlopen,
    )
    provider = OpenAICompatibleNewsProvider(
        base_url="http://127.0.0.1:8888/v1",
        model="local-test",
    )

    with pytest.raises(LocalModelError, match="endpoint is unavailable"):
        provider.analyze(title="Headline", text="Article body.", schema={})


@pytest.mark.parametrize(
    "max_response_bytes", [0, -1, 10_000_001, True, 1.5]
)
def test_provider_rejects_invalid_response_size_limit(max_response_bytes: object) -> None:
    with pytest.raises(ValueError, match="max_response_bytes"):
        OpenAICompatibleNewsProvider(
            base_url="http://127.0.0.1:8888/v1",
            model="local-test",
            max_response_bytes=max_response_bytes,  # type: ignore[arg-type]
        )


def test_provider_rejects_response_larger_than_configured_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = _FakeResponse(
        json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode("utf-8")
    )

    def fake_urlopen(request: Any, timeout: float) -> _FakeResponse:
        return response

    monkeypatch.setattr("app.adapters.llm.openai_compatible.urlopen", fake_urlopen)
    provider = OpenAICompatibleNewsProvider(
        base_url="http://127.0.0.1:8888/v1",
        model="local-test",
        max_response_bytes=8,
    )

    with pytest.raises(LocalModelError, match="exceeds configured size limit"):
        provider.analyze(title="Title", text="Body", schema={})

    assert response.read_size == 9
