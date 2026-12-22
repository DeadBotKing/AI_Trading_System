"""AG-UI streaming adapter for an injected, advisory-only supervisor service."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, Protocol

from ag_ui.core import (
    PROTOCOL_VERSION,
    RunAgentInput,
    RunFinishedEvent,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

MAX_OPERATOR_MESSAGE_CHARS = 12_000


class SupervisorHandler(Protocol):
    """Read-only supervisor conversation boundary; implementations own the AI logic."""

    async def respond(self, message: str, *, thread_id: str) -> str: ...


def _content_as_text(content: Any) -> str:
    """Normalize AG-UI text content without accepting arbitrary multimodal payloads."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, Sequence) and not isinstance(content, (str, bytes)):
        fragments: list[str] = []
        for item in content:
            if isinstance(item, Mapping):
                item_type = item.get("type")
                value = item.get("text")
            else:
                item_type = getattr(item, "type", None)
                value = getattr(item, "text", None)
            if item_type == "text" and isinstance(value, str):
                fragments.append(value)
        return "\n".join(fragments).strip()
    return ""


def latest_operator_message(input_data: RunAgentInput) -> str:
    """Return the latest user text message, enforcing a bounded plain-text input."""
    for message in reversed(input_data.messages):
        if message.role == "user":
            text = _content_as_text(message.content)
            if not text:
                raise ValueError("The latest operator message must contain plain text")
            if len(text) > MAX_OPERATOR_MESSAGE_CHARS:
                raise ValueError("The operator message exceeds the configured size limit")
            return text
    raise ValueError("No operator message was supplied")


def create_agui_app(handler: SupervisorHandler) -> FastAPI:
    """Create the local AG-UI endpoint around a separately implemented supervisor."""
    app = FastAPI(title="AI Trading System — Operator Workspace", docs_url=None, redoc_url=None)

    def capabilities_document() -> dict[str, Any]:
        """Describe only the AG-UI features this read-only endpoint implements."""
        return {
            "identity": {
                "name": "AI Trading System Master Supervisor",
                "type": "custom",
                "description": (
                    "Read-only trading-system evidence review; "
                    "no tools or execution authority."
                ),
                "version": "0.1.0",
            },
            "transport": {"streaming": True},
            "tools": {"supported": False, "clientProvided": False},
            "state": {"persistentState": False, "memory": False},
        }

    @app.get("/ag-ui", include_in_schema=False)
    @app.get("/ag-ui/capabilities", include_in_schema=False)
    async def get_capabilities() -> dict[str, Any]:
        return capabilities_document()

    @app.post("/ag-ui")
    async def run_supervisor(input_data: RunAgentInput, request: Request) -> StreamingResponse:
        encoder = EventEncoder(accept=request.headers.get("accept") or "text/event-stream")
        try:
            operator_message = latest_operator_message(input_data)
        except ValueError as exc:
            error_message = str(exc)

            async def invalid_input_events() -> AsyncIterator[str]:
                yield encoder.encode(
                    RunStartedEvent(
                        thread_id=input_data.thread_id,
                        run_id=input_data.run_id,
                        protocol_version=PROTOCOL_VERSION,
                    )
                )
                message_id = str(uuid.uuid4())
                yield encoder.encode(TextMessageStartEvent(message_id=message_id, role="assistant"))
                yield encoder.encode(
                    TextMessageContentEvent(message_id=message_id, delta=error_message)
                )
                yield encoder.encode(TextMessageEndEvent(message_id=message_id))
                yield encoder.encode(
                    RunFinishedEvent(thread_id=input_data.thread_id, run_id=input_data.run_id)
                )

            return StreamingResponse(invalid_input_events(), media_type=encoder.get_content_type())

        async def response_events() -> AsyncIterator[str]:
            yield encoder.encode(
                RunStartedEvent(
                    thread_id=input_data.thread_id,
                    run_id=input_data.run_id,
                    protocol_version=PROTOCOL_VERSION,
                )
            )
            message_id = str(uuid.uuid4())
            yield encoder.encode(TextMessageStartEvent(message_id=message_id, role="assistant"))
            try:
                response = await handler.respond(operator_message, thread_id=input_data.thread_id)
                if not isinstance(response, str) or not response.strip():
                    raise RuntimeError("Supervisor returned an empty response")
                yield encoder.encode(TextMessageContentEvent(message_id=message_id, delta=response))
            except Exception:
                # Avoid leaking local paths, credentials, or internal exception details.
                yield encoder.encode(
                    TextMessageContentEvent(
                        message_id=message_id,
                        delta="Supervisor request failed. Check the local service logs.",
                    )
                )
            yield encoder.encode(TextMessageEndEvent(message_id=message_id))
            yield encoder.encode(
                RunFinishedEvent(thread_id=input_data.thread_id, run_id=input_data.run_id)
            )

        return StreamingResponse(response_events(), media_type=encoder.get_content_type())

    return app
