# OpenBot / AG-UI Operator Workspace Integration

**Status:** Transport adapter implemented; OpenBot client configuration and the production Master Supervisor handler remain pending.

## Purpose

OpenBot is the operator-facing workspace. This repository remains the source of truth for agent logic, persistence, orchestration and trading safety. AG-UI is the boundary between the workspace and a local Python service; it does not transfer trading authority to the UI.

## Install the optional workspace runtime

    python -m pip install -e ".[dev,workspace]"

The optional dependencies are ag-ui-protocol, FastAPI and Uvicorn. Core installs do not require the workspace stack.

## Adapter contract

The factory app.agent_workspace.agui.create_agui_app(handler) mounts POST /ag-ui. The injected handler must implement an asynchronous respond(message, thread_id=...) -> str method and must call the actual advisory supervisor service. The adapter:

- accepts only the latest plain-text operator message and enforces a 12,000-character limit;
- streams AG-UI run and text-message lifecycle events using SSE;
- returns generic errors to the client without leaking exception details;
- exposes no broker, order, risk-approval, model-promotion or configuration-mutation tools.

Example wiring once the real supervisor service is available:

    from app.agent_workspace.agui import create_agui_app
    from app.services.supervisor import SupervisorService
    app = create_agui_app(SupervisorService(...))

The example is illustrative: SupervisorService is not yet implemented and must not be represented as available.

## Local-only deployment rules

Run Uvicorn bound explicitly to loopback, for example 127.0.0.1, never 0.0.0.0. Do not expose this endpoint through a reverse proxy or public tunnel. OpenBot and this service are intended for the same trusted Windows workstation in v1. A future multi-user deployment requires authentication, authorization scopes, CSRF/origin controls and per-thread isolation before it is enabled.

## Remaining integration work

1. Implement the Master Supervisor service and its read-only query interface against persisted decision/review records.
2. Add an application entry point that injects that real service into create_agui_app and enforces loopback binding.
3. Configure the OpenBot client to connect to the local AG-UI endpoint; validate the exact OpenBot release connector settings and license before packaging.
4. Add end-to-end tests for OpenBot-to-AG-UI streaming and verify that no UI action can reach Agent 7 or bypass Agent 8.

No OpenBot template, hosted service, paid inference endpoint or cloud fallback is introduced by this adapter.
