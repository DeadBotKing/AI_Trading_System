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

Bind to loopback by default. Add local authentication/session protection for mutating actions. Protect against CSRF where applicable, validate all inputs server-side, rate-limit sensitive endpoints and never expose secrets in browser code. Do not permit direct order placement from the frontend; all orders pass through Agent 7 and Agent 8.

## 6. Accessibility and usability

Responsive layout, clear units/timezones, explicit stale-data warnings, readable error details, keyboard navigation and no misleading green success state when an operation is merely queued.