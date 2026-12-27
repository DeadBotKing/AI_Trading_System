# Local Web Dashboard Specification

## 1. Purpose

Provide a browser-based control and monitoring interface served locally by the Windows 11 host. Default address: `http://127.0.0.1:8000` (configurable). It must not require public hosting.

## 2. Suggested stack

- Backend: FastAPI.
- Frontend: React + TypeScript (or a comparably maintainable framework).
- Charts: a maintained financial/time-series chart library.
- API contracts: OpenAPI-generated/validated types where practical.
- Live updates: WebSocket or server-sent events with reconnect and backoff.

Keep frontend and backend independently testable.

## 3. Main screens

1. **Overview:** system status, account mode (must visibly say DEMO), equity/balance, open positions, daily P&L, feed health and kill-switch status.
2. **Agents:** state, last run, latency, input freshness, output summary, errors and version.
3. **Market:** instrument selector, timeframe selector, candles, spread and quantitative overlays.
4. **News:** collected articles, publication/ingestion time, source and Agent 4 assessment.
5. **Forecasts & decisions:** forecasts, uncertainty, proposed trade, abstentions and evidence.
6. **Risk:** exposure, risk-to-stop, limits, approval/rejection reasons and daily loss/drawdown status.
7. **Execution:** orders, fills, broker responses, reconciliation and errors.
8. **Backtesting:** run configuration, progress, equity curve, drawdown, metrics and downloadable report.
9. **Research:** Agent 9 knowledge base, experiments, candidate versions and promotion status.
10. **Settings:** instruments, timeframes, providers, model selection, thresholds and system configuration.
11. **Audit:** searchable chronological event trail.

## 4. Operator controls

- Start/stop data collection.
- Start/stop analysis cycle.
- Start evaluation run.
- Enable/disable new demo entries.
- Emergency stop.
- Request orderly shutdown.

Destructive or financially consequential operations require confirmation and clear state feedback. UI must distinguish blocking new orders from closing existing positions.

## 5. Security and reliability

Bind to loopback by default and require username/password authentication for dashboard access and mutating actions. Protect against CSRF where applicable, validate all inputs server-side, rate-limit sensitive endpoints and never expose secrets in browser code. Do not permit direct order placement from the frontend; all orders pass through Agent 7 and Agent 8.

## 6. Accessibility and usability

Responsive layout, clear units/timezones, explicit stale-data warnings, readable error details, keyboard navigation and no misleading green success state when an operation is merely queued.

## 7. Operator-approved authentication and network policy (D6)

- Require a local username and password; never store plaintext passwords. Store only a verifier produced by an established password-hashing scheme with appropriate parameters.
- Bind the API/dashboard to loopback (`127.0.0.1`) by default. LAN access is disabled by default and must require an explicit operator configuration change.
- If LAN access is explicitly enabled in a future configuration, document and enforce appropriate authentication, transport protection, firewall/network restrictions and session controls. Do not expose the dashboard/API directly to the public internet in v1.
- Protect sessions and mutating actions; implement CSRF protection where applicable, server-side authorization and audit logging. Secrets must not be placed in browser code.

## 8. Master Supervisor and manual-analysis journal screens

Add a **Supervisor** workspace showing pre-outcome reviews separately from post-outcome assessments, immutable decision packets, evidence-backed findings, recurring fault categories, sample counts/uncertainty, Agent 9 recommendations, Agent 10 candidate evaluations, operator approvals and rollback history. Add a **Manual Analysis Journal** view linking operator-supplied MT5 snapshots, ChatGPT analysis, operator action and later outcome. Filter by symbol, timeframe, agent, model/strategy version, date and market regime.

The screens are read-only for findings. Candidate promotion is a separately authorized backend command with explicit confirmation and exact candidate-hash binding. The UI must never expose an order-placement action for ChatGPT or the supervisor. Existing Agent 8/Agent 7 gates remain mandatory. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).
