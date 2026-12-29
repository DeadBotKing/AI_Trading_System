# System Architecture

## 1. Deployment topology

All core services run on one Windows 11 workstation:

- MT5 desktop terminal (broker demo account).
- Python application runtime.
- FastAPI backend and local web UI.
- Agent orchestrator.
- PostgreSQL/TimescaleDB.
- PostgreSQL-backed durable job queue and in-process scheduler (no Redis dependency in v1).
- Local model runtime (Unsloth Desktop/Studio through a provider adapter).
- OpenBot operator workspace connected to the repository's agents through AG-UI (optional presentation/integration layer; not the trading authority).
- Backtesting and research workers.

The dashboard is served locally and binds to `127.0.0.1` by default. OpenBot is the selected agent workspace for operator interaction; its personal local desktop setup is optional and must not be required for core trading services. External data providers are accessed only for permitted market/news data.

## 2. Logical layers

### Presentation layer
Local web dashboard. It calls the backend API; it never connects directly to MT5, PostgreSQL or the local model runtime.

### Application/control layer
FastAPI, authentication/session controls for local use, orchestration, configuration validation, job management, health checks and emergency stop.

### Agent layer
Ten separately testable logical agents. Agents should be Python modules/services with explicit input/output contracts. They do not share mutable global state.

### Domain services
Risk engine, order validation, broker adapter, point-in-time data service, feature pipeline, model registry, backtest engine and reporting engine.

### Infrastructure layer
PostgreSQL (TimescaleDB optional after need/Windows-path verification), filesystem artifact store, shared local model runtime behind an adapter, and MT5 terminal.

## 3. Component boundaries

- Only the MT5 adapter may import/use the MetaTrader5 package.
- Only Agent 7's execution service may invoke order_send or equivalent order-submission calls.
- The risk engine is independent of LLM output and must use deterministic calculations.
- The point-in-time data service is the only historical-data interface exposed to backtest agents.
- Agent 9 cannot write to active strategy/model registry aliases.
- Agent 10 writes immutable evaluation runs and reports.
- The dashboard has no direct database write privileges; mutations go through validated API commands.

## 4. Suggested repository layout

```text
AI_Trading_System/
  app/
    api/
    core/
    orchestration/
    agents/
      agent_01_market_data/
      agent_02_quant_analysis/
      agent_03_news_collector/
      agent_04_news_intelligence/
      agent_05_forecasting/
      agent_06_decision/
      agent_07_execution/
      agent_08_risk_portfolio/
      agent_09_research_learning/
      agent_10_testing_evaluation/
    domain/
    services/
    adapters/
      mt5/
      news/
      llm/
    data/
    backtesting/
    dashboard/
  migrations/
  configs/
  scripts/
  tests/
    unit/
    integration/
    contract/
    backtesting/
    safety/
  docs/
  artifacts/             # runtime-only; gitignored
  logs/                  # runtime-only; gitignored
  .env.example
  pyproject.toml
  README.md
```

## 5. Orchestration state machine

A normal decision cycle should be explicit:
`IDLE -> DATA_CHECK -> ANALYSIS -> FORECAST -> DECISION -> RISK_CHECK -> EXECUTION_CHECK -> SUBMITTED/REJECTED -> RECONCILIATION -> COMPLETE`.

Any critical failure transitions to `ABORTED_NO_TRADE`. A kill-switch transitions to `HALTED`. State transitions must be persisted so a restart cannot accidentally repeat an order.

## 6. Reliability

- Use bounded retries with exponential backoff for transient data/provider failures.
- Never retry an order submission blindly. Reconcile with broker order/deal history first.
- Use correlation IDs across all agent events.
- Define health/readiness endpoints for API, PostgreSQL, model runtime and MT5 terminal.
- Graceful shutdown must stop new cycles, preserve state and reconcile in-flight orders.
- Provide a degraded mode where research/backtesting can run without MT5; execution must remain disabled.

## 7. Technology choices

Use Python 3.11 or a currently supported compatible version after validating MetaTrader5, ML and database dependencies on Windows 11. Pin dependencies. Use LangGraph only where its state/checkpoint semantics add value; keep agent logic independent of the orchestration framework so it can be unit-tested.

## 8. Operator-approved architecture decisions (2026-12-18)

- Orchestration is a custom persisted FSM. Persist transitions/checkpoints in PostgreSQL; persist before/after external side effects; use idempotency keys. An uncertain MT5 submission must be reconciled against broker state before any retry. Keep an orchestration port so a future framework change does not require rewriting agent logic.
- PostgreSQL is the only required database/queue infrastructure in v1. The durable queue uses idempotent enqueue, UTC availability, transaction-scoped `FOR UPDATE SKIP LOCKED` claims, positive leases, retry and stale-claim recovery. `InProcessScheduler` materializes deterministic interval slots into that queue; missed slots are coalesced to the latest due slot. Redis is explicitly out of scope for v1. TimescaleDB is optional, not a prerequisite.
- The scheduler is a queue producer, not a worker daemon: the application host registers schedules and calls `run_due()`. It does not execute jobs or start a background thread. Workers must commit claims promptly and handle cooperative shutdown/cancellation separately.
- Ten agents remain logically independent, with separate state, permissions, typed contracts and audit trails. They call a shared local-LLM serving/provider layer; reuse a loaded model where supported and bound concurrency/queue depth according to measured resources. Do not load ten model copies by default.
- CPU-only inference is the baseline. GPU acceleration is optional, detected and compatibility-checked at runtime; failure must not compromise deterministic risk/order-safety services.
- Dashboard authentication is username/password, bound to loopback by default. LAN access remains disabled unless explicitly configured and secured.
- Deployment is an installable Windows 11 application with persistent data/configuration separated from application files and a controlled updater/rollback path. See `WINDOWS_DEPLOYMENT.md`.

## 9. Supervisory intelligence layer

Add a separate Master Supervisor service above the ten-agent layer. It consumes immutable decision snapshots and audit events through read-only, point-in-time-scoped interfaces. It issues advisory pre-outcome reviews and separately appends post-outcome assessments. It may create findings and recommendations but cannot submit orders, issue risk tokens, alter active registry aliases or promote candidates. Agent 9 authors candidate changes; Agent 10 independently evaluates them; the operator approves promotion. Keep the supervisor outside the execution critical path: it must not weaken or replace Agent 8/Agent 7 controls.

The interim operator-assisted mode uses the same canonical decision/evidence/outcome contracts. MT5 desktop runs on the operator's Windows machine; ChatGPT analysis is initiated by the operator from supplied snapshots. A future read-only MT5 bridge is exposed through an authenticated local adapter, not by exposing MT5 or localhost to the public internet. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).


## 10. Unsloth and OpenBot integration boundaries

- Unsloth Desktop/Studio serves the selected local model through its OpenAI-compatible API. Agent code depends only on the repository-owned model-provider contract, never on Unsloth-specific SDK internals.
- OpenBot is the operator workspace. The ten Python agents and Master Supervisor remain owned by this repository and are exposed to OpenBot through AG-UI adapters. OpenBot must not replace the persisted PostgreSQL-backed state machine or become an alternate path to MT5 order submission.
- All order authority remains constrained: Agent 7 alone may submit an order, and Agent 8 deterministic risk approval remains mandatory. OpenBot tools, browser/computer capabilities and approvals cannot grant an exception to these controls.
- Keep OpenBot optional at runtime. If it is stopped, data collection, model inference, backtesting, deterministic risk controls and demo execution safety must continue to work through the local application interfaces.
- The OpenBot application template is MIT-licensed, but CopilotKit Intelligence has separate licensing. The free personal local desktop path is the v1 target; production/team deployments must be re-evaluated for licensing and cost before adoption.
