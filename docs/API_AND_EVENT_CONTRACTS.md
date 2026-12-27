# API and Event Contracts Reference

**Source baseline refreshed:** 03d2a91d820ea564d2007c60d8bc42ab6168e0de  
**Primary implementation:** app/agent_workspace/server.py, app/agent_workspace/agui.py, app/dashboard/security.py, app/dashboard/auth.py.

> This document lists the routes found in the source at the inspection baseline. The implementation and generated OpenAPI schema are authoritative. Re-fetch source before changing any route or claiming a new endpoint exists.

## 1. Application construction and network boundary

The application factory is create_app(environment: Mapping[str, str] | None = None) in app/agent_workspace/server.py.

Startup behavior observed:
- DATABASE_URL is mandatory.
- The parsed PostgreSQL host must be one of 127.0.0.1, localhost or ::1; a non-loopback DB host is rejected.
- LocalLLMSettings is loaded from the supplied environment.
- OpenAICompatibleNewsProvider is constructed for the local Supervisor provider.
- SQLAlchemy engine/session factory are created.
- MasterSupervisorService and the AG-UI app are attached.
- Dashboard static assets must exist in the installed package.
- DashboardAuthSettings and DashboardAuthenticator are created and security middleware is installed.
- Dashboard and Supervisor routes are registered on the app.

Do not expose the service to LAN/public networks in v1. The dashboard middleware independently enforces loopback client addresses.

## 2. Authentication and CSRF

Source: app/dashboard/security.py and app/dashboard/auth.py.

Observed behavior:
- POST /auth/login is the unauthenticated login route.
- GET / and GET/HEAD /static/* are permitted without a session so the login UI can load.
- Other application routes require a valid session cookie.
- Non-loopback clients are rejected with HTTP 403 (the test client has a test-only exception).
- Authenticated state-changing requests require x-csrf-token matching the session CSRF token.
- Login attempts are rate-limited; origin is checked when supplied.
- Session cookie is HttpOnly, SameSite=Strict, path=/, with configured secure flag and TTL.
- Logout revokes the session and deletes the cookie.
- Password verifier/session handling is implemented in DashboardAuthenticator; never store plaintext passwords.

Routes:
| Method | Path | Purpose |
|---|---|---|
| POST | /auth/login | Authenticate and issue session + CSRF token |
| GET | /auth/session | Return authenticated identity and CSRF token |
| POST | /auth/logout | Revoke session |

Do not weaken middleware exclusions or CSRF checks without security review and regression tests.

## 3. Dashboard read API

All endpoints below are GET and require an authenticated loopback session (except the public login shell/static assets noted above).

| Method | Path | Query parameters | Response intent |
|---|---|---|---|
| GET | /dashboard/overview | none | Overview/status summary |
| GET | /dashboard/agents | limit 1..200, default 50 | Agent activity |
| GET | /dashboard/market | instrument optional (max 32), timeframe optional (max 8), limit 1..200 default 50 | Market records |
| GET | /dashboard/news | limit 1..200 default 50 | News revisions |
| GET | /dashboard/forecasts | limit 1..200 default 50 | Forecast records |
| GET | /dashboard/decisions | limit 1..200 default 50 | Decision/proposal records |
| GET | /dashboard/risk | limit 1..200 default 50 | Risk snapshot |
| GET | /dashboard/execution | limit 1..200 default 50 | Execution event history and explicit order_submission_available=false |
| GET | /dashboard/backtests | limit 1..200 default 50 | Evaluation runs |
| GET | /dashboard/research | limit 1..200 default 50 | Research artifacts |
| GET | /dashboard/supervisor | limit 1..200 default 50 | Supervisor reviews |
| GET | /dashboard/audit | limit 1..200 default 100 | Audit events |
| GET | /dashboard/settings | none | Sanitized settings snapshot |

The query implementation is in app/dashboard/queries.py. It uses bounded limits and serializes data for display. Keep the dashboard read-only: queries must not become an alternative write path to the database or broker.

SQLAlchemy errors in dashboard queries are converted to a generic HTTP 503 response; do not leak credentials or raw DB internals in API errors.

## 4. Supervisor research routes

Both routes use SupervisorResearchRequest:
- query: string, length 1..256.
- max_results: integer, default 5, range 1..10.

| Method | Path | Purpose |
|---|---|---|
| POST | /supervisor/research/brief | Retrieve public evidence and summarize it |
| POST | /supervisor/research | Retrieve structured public research evidence |

These routes are authenticated and state-changing HTTP methods require the session CSRF token, even though their semantic action is research. ValueError is returned as HTTP 400; WebResearchError is returned as a generic HTTP 502.

They do not authorize a trade, modify risk settings or submit orders.

## 5. AG-UI endpoints

Source: app/agent_workspace/agui.py.

Observed routes:
- GET /ag-ui/capabilities — describes the AG-UI capability document.
- POST /ag-ui — accepts RunAgentInput and returns a StreamingResponse with AG-UI events.
- GET /ag-ui — mounted/hidden from OpenAPI as an endpoint alias/entry route in the implementation.

The operator message size is bounded by MAX_OPERATOR_MESSAGE_CHARS = 12_000. The handler protocol is async respond(message: str, *, thread_id: str) -> str. Invalid inputs return a controlled event stream rather than passing untrusted content directly to the Supervisor.

Inspect the installed ag-ui-protocol version and current source types before changing event names/payloads. Keep event streams advisory and prevent them from acquiring execution privileges.

## 6. Explicitly absent capabilities

At the inspected baseline:
- There is no dashboard order-submission route.
- /dashboard/execution explicitly returns order_submission_available=false.
- The MT5 read API is a separate read-only server; its POST/PUT/PATCH/DELETE methods are rejected.
- No dashboard route may call MT5 order_send.
- Supervisor research routes do not execute trading actions.

Do not tell a developer that a capability exists unless a route and its tests are present in the current tree. If adding a future endpoint, require a typed request/response model, authentication, authorization, CSRF, rate/resource limits, audit behavior, negative tests and an explicit product/safety approval where applicable.

## 7. Contract change procedure

For every API/event change:
1. Inspect route implementation, dependencies, middleware and frontend consumers.
2. Record request/response schema, status codes, auth/CSRF requirements and error behavior.
3. Add positive, invalid-input, unauthenticated, non-loopback, CSRF and DB-failure tests as applicable.
4. Update this document and WEB_DASHBOARD.md.
5. Run all Windows CI jobs and PostgreSQL integration.
6. Do not treat a successful HTTP test as target-machine security commissioning.
