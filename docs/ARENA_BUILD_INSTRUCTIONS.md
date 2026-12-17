# Arena Agent — Master Build Instructions

You are the senior software architect and implementation agent for this repository. Build the AI Trading System strictly from the specifications in this repository. Treat the documentation as the product contract. Do not replace requirements with a simplified demo without clearly identifying the gap.

## 1. First action: inspect and plan

Before editing code:
1. Read every document in `docs/` and the root README.
2. Inspect the repository and report its current state.
3. Produce `docs/IMPLEMENTATION_PLAN.md` with architecture decisions, dependency compatibility risks on Windows 11, milestones, file tree and test strategy.
4. Identify unresolved choices explicitly. Do not silently invent broker/provider credentials, symbol mappings, GPU capability or historical data availability.
5. Do not begin a large implementation until the plan is internally consistent with the specifications.

## 2. Required development approach

Implement in small, reviewable milestones. At the end of each milestone:
- Run formatting, static analysis, type checks and relevant tests.
- Report commands executed and exact pass/fail counts.
- List files created/changed.
- List known limitations and remaining work.
- Update implementation status in the plan.
- Do not claim a feature is complete unless its acceptance tests pass.

Use clean architecture, dependency injection, typed interfaces, Pydantic schemas, UTC timestamps, structured logging and explicit error types. Pin dependencies and document why each major dependency is required. Keep business logic independent from UI, database and MT5 adapters.

## 3. Milestone sequence

**M0 — Repository foundation**
- Python project metadata, lint/type/test configuration, pre-commit optional, CI, .gitignore, .env.example, README and package structure.
- No secrets or real broker credentials.

**M1 — Domain contracts and safety core**
- Typed schemas for instruments, quotes, bars, news, features, forecasts, trade proposals, risk decisions and order lifecycle.
- State machine, configuration validation, kill switch and demo-only guard.
- Unit tests proving live-account rejection and invalid/stale data abstention.

**M2 — Persistence and point-in-time data service**
- Database migrations and repositories.
- Market/news schema, immutable snapshots and point-in-time query API.
- Tests proving records after as-of time are inaccessible.

**M3 — MT5 read-only integration**
- Terminal connection, demo-account identification, symbol discovery, broker metadata and historical/live market data.
- No order submission yet.
- Mock adapter for CI and tests.

**M4 — Agents 1–4**
- Data collection, quantitative features, news collection adapter framework and news intelligence.
- Provider interfaces; do not hard-code paid API keys or scrape against terms.

**M5 — Agents 5–6**
- Forecast baselines, evaluation metrics, decision proposal and NO_TRADE behaviour.
- Walk-forward training discipline.

**M6 — Agents 9–10 research/evaluation**
- Point-in-time simulation, frozen predictions, cost-aware broker simulator, reports and immutable holdout controls.
- This milestone must pass leakage tests before any automated execution work.

**M7 — Agent 8 risk engine**
- Deterministic sizing, exposure, limits, one-time approval token and independent tests.

**M8 — Agent 7 demo execution**
- Only after all previous safety tests pass.
- Implement order_check, idempotency, order submission, reconciliation and emergency stop.
- Add integration tests using mocks; live-account rejection must be proven.

**M9 — API and local web dashboard**
- Monitoring, configuration, backtesting, audit and operator controls.
- UI cannot bypass backend gates.

**M10 — Windows packaging and commissioning**
- Setup/doctor/start/stop scripts, hardware detection, backups, operator manual and full acceptance test on Windows 11.

## 4. Non-negotiable restrictions

- V1 is demo-only. Do not implement a live-trading switch, even as a hidden feature.
- Only Agent 7 may submit orders.
- Agent 8 approval is mandatory and bound to the exact order payload.
- Risk checks must be deterministic and fail closed.
- No trade without required protective stop loss.
- Never blindly retry an uncertain order submission.
- Never allow agents under evaluation to access future data.
- Agent 9 cannot directly edit or promote active strategies/models.
- Agent 10 must preserve an untouched final holdout.
- No fabricated broker metadata, data, backtest results or test outcomes.
- No cloud LLM fallback in the trading decision path.
- Do not commit secrets, local databases, logs, model weights or user data.

## 5. Engineering quality

- Add unit tests for every calculation and state transition.
- Add contract tests for agent schemas.
- Add integration tests for database, MT5 adapter and API using mocks/fixtures.
- Add safety tests for demo-only guard, kill switch, risk rejection, stale data, duplicate orders and failed reconciliation.
- Add leakage tests with deliberately future-dated market and news records.
- Add deterministic fixtures and fixed seeds for reproducibility.
- Use decimal arithmetic for money, prices and volume where precision matters.
- Document units and timezone for every timestamp/price/quantity field.
- Handle partial fills, rejected orders, disconnects, restarts and clock skew.

## 6. No false completion

If Arena's environment cannot run Windows-specific MT5 integration or GPU inference, implement adapter interfaces and mock tests, label integration as NOT VALIDATED ON TARGET WINDOWS, and provide exact operator steps for target-machine validation. Do not claim broker connection or actual trading has been tested unless it has.

## 7. Reporting format

After each milestone provide:
- Milestone and status.
- Implemented capabilities.
- Files changed.
- Commands/tests and exact results.
- Security/safety implications.
- Known limitations.
- Next milestone proposal.

Stop at milestone boundaries and request operator approval before moving into higher-risk phases, especially M8 demo order execution.