"""Input-boundary tests for the optional AG-UI workspace adapter."""

from __future__ import annotations

import asyncio

from types import SimpleNamespace

import pytest
from ag_ui.core import RunAgentInput
from app.agent_workspace.agui import create_agui_app, latest_operator_message


def _input(messages: list[dict[str, object]]) -> RunAgentInput:
    return RunAgentInput.model_validate(
        {
            "threadId": "thread-test",
            "runId": "run-test",
            "messages": messages,
            "state": {},
            "tools": [],
            "context": [],
            "forwardedProps": {},
        }
    )


def test_latest_operator_message_ignores_prior_assistant_message() -> None:
    payload = _input(
        [
            {"id": "a1", "role": "assistant", "content": "Earlier response"},
            {"id": "u1", "role": "user", "content": "Review the latest forecast"},
        ]
    )
    assert latest_operator_message(payload) == "Review the latest forecast"


def test_latest_operator_message_extracts_text_blocks() -> None:
    payload = _input(
        [
            {
                "id": "u1",
                "role": "user",
                "content": [{"type": "text", "text": "Check risk"}],
            }
        ]
    )
    assert latest_operator_message(payload) == "Check risk"


def test_latest_operator_message_rejects_non_text_content() -> None:
    payload = _input([{"id": "u1", "role": "user", "content": "placeholder"}])
    payload.messages[0].content = [SimpleNamespace(type="image")]
    with pytest.raises(ValueError, match="plain text"):
        latest_operator_message(payload)


def test_latest_operator_message_enforces_size_limit() -> None:
    payload = _input([{"id": "u1", "role": "user", "content": "x" * 12_001}])
    with pytest.raises(ValueError, match="size limit"):
        latest_operator_message(payload)


class _UnusedHandler:
    async def respond(self, message: str, *, thread_id: str) -> str:
        return "advisory response"


def test_agui_endpoint_advertises_only_implemented_capabilities() -> None:
    app = create_agui_app(_UnusedHandler())
    capability_routes = {
        route.path: route
        for route in app.routes
        if getattr(route, "path", None) in {"/ag-ui", "/ag-ui/capabilities"}
        and "GET" in getattr(route, "methods", set())
    }

    assert set(capability_routes) == {"/ag-ui", "/ag-ui/capabilities"}
    for route in capability_routes.values():
        capabilities = asyncio.run(route.endpoint())
        assert capabilities["transport"] == {"streaming": True}
        assert capabilities["tools"] == {"supported": False, "clientProvided": False}
        assert capabilities["state"] == {"persistentState": False, "memory": False}
        assert capabilities["identity"]["name"] == "AI Trading System Master Supervisor"
