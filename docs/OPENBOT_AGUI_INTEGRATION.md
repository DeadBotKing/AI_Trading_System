# OpenBot / AG-UI Operator Workspace Integration

**Status:** The local AG-UI transport, read-only Master Supervisor service and loopback application factory are implemented. The OpenBot frontend connection and a real Unsloth Desktop/PostgreSQL end-to-end run remain pending.

## Purpose

OpenBot is the intended operator-facing workspace. This repository remains the source of truth for agent logic, persistence, orchestration and trading safety. AG-UI is the boundary between the workspace and a local Python service; it does not transfer trading authority to the UI.

## Install the optional workspace runtime

    python -m pip install -e ".[dev,workspace]"

The optional dependencies are ag-ui-protocol, FastAPI, Uvicorn and python-dotenv. Core installs do not require the workspace stack.

## Start the local service

Configure `.env` from `.env.example` with a PostgreSQL `DATABASE_URL`, the Unsloth Desktop loopback endpoint (normally `http://127.0.0.1:8888/v1`) and the exact local model identifier. Then start the app factory:

    uvicorn --factory app.agent_workspace.server:create_app --env-file .env --host 127.0.0.1 --port 8000

The AG-UI endpoint is `http://127.0.0.1:8000/ag-ui`. It accepts `POST /ag-ui` and exposes the same capability document at `GET /ag-ui` and `GET /ag-ui/capabilities`, as expected by AG-UI clients such as OpenBot. The capability document advertises SSE streaming and explicitly declares that the agent provides no tools, accepts no client-provided tools, and has no persistent thread memory. Both PostgreSQL and the inference endpoint are restricted to loopback addresses by the app factory; it does not silently substitute a remote provider or cloud service.

## Connect OpenBot

In OpenBot, open **Bots → New Bot → Connect a custom agent**, then register the AG-UI endpoint. OpenBot documents support for custom AG-UI endpoints. If the OpenBot backend rejects a private endpoint, its server-side `AGENT_ENDPOINT_ALLOWED_HOSTS` setting must explicitly allow the exact host and port.

Important network distinction: `127.0.0.1` always means the machine or container making the request. If OpenBot's backend runs inside Docker, its own `127.0.0.1` is not the Windows host. Do not solve that by exposing this service on every network interface. A host-gateway/container-network deployment and matching firewall rule must be designed and tested before connecting across that boundary.

## Master Supervisor service

`app.agent_workspace.supervisor.MasterSupervisorService` is the injected AG-UI handler. It:

- reads only the latest bounded records from trade proposals, forecasts, research artifacts, evaluation runs and supervisor records;
- uses a PostgreSQL read-only transaction for evidence retrieval;
- projects JSON payloads onto an explicit allowlist before sending them to the local model;
- validates the model response against a strict Pydantic schema;
- rejects citations to record IDs absent from the supplied evidence snapshot;
- separates observations from hypotheses, missing evidence and suggested next steps.

The current service is a read-only evidence Q&A/review slice. It does not yet implement the complete pre-outcome/post-outcome review lifecycle, findings persistence, candidate evaluation workflow or long-term thread memory.

## Adapter contract

The factory `app.agent_workspace.agui.create_agui_app(handler)` mounts `POST /ag-ui`. The handler implements an asynchronous `respond(message, thread_id=...) -> str` method. The adapter:

- accepts only the latest plain-text operator message and enforces a 12,000-character limit;
- streams AG-UI run and text-message lifecycle events using SSE;
- returns generic errors to the client without leaking exception details;
- exposes no broker, order, risk-approval, model-promotion or configuration-mutation tools.

## Safety and deployment boundaries

Bind Uvicorn explicitly to `127.0.0.1`, never `0.0.0.0`. Do not expose this endpoint through a reverse proxy or public tunnel. OpenBot and this service are intended for the same trusted Windows workstation in v1. A future multi-user deployment requires authentication, authorization scopes, CSRF/origin controls and per-thread isolation before it is enabled.

The Master Supervisor is advisory only. Agent 8 remains the deterministic risk authority; Agent 7 remains the sole order submitter; live trading remains disabled. No UI action is allowed to bypass these boundaries.

## Remaining integration work

1. Confirm the OpenBot desktop/backend network topology on Windows and allow only the required private endpoint.
2. Connect OpenBot using Bots → New Bot → Connect a custom agent and run a real browser-to-service streaming test.
3. Add end-to-end tests against a local Unsloth Desktop endpoint and PostgreSQL instance.
4. Implement append-only pre-outcome/post-outcome reviews and findings/recommendations persistence only after the decision/outcome evidence contracts are complete.
5. Add authentication and per-thread authorization before any non-loopback deployment.

No hosted service, paid inference endpoint, cloud fallback, broker action or automatic strategy/model promotion is introduced by this integration.
