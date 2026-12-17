# System Architecture

## 1. Deployment topology

All core services run on one Windows 11 workstation:

- MT5 desktop terminal (broker demo account).
- Python application runtime.
- FastAPI backend and local web UI.
- Agent orchestrator.
- PostgreSQL/TimescaleDB.
- Redis (optional but recommended for background jobs and event queues).
- Local model runtime (Ollama behind an adapter).
- Backtesting and research workers.

The dashboard is served locally and binds to `127.0.0.1` by default. External data providers are accessed only for permitted market/news data.

## 2. Logical layers

### Presentation layer
Local web dashboard. It calls the backend API; it never connects directly to MT5, PostgreSQL or Ollama.

### Application/control layer
FastAPI, authentication/session controls for local use, orchestration, configuration validation, job management, health checks and emergency stop.

### Agent layer
Ten separately testable logical agents. Agents should be Python modules/services with explicit input/output contracts. They do not share mutable global state.

### Domain services
Risk engine, order validation, broker adapter, point-in-time data service, feature pipeline, model registry, backtest engine and reporting engine.

### Infrastructure layer
PostgreSQL/TimescaleDB, Redis, filesystem artifact store, Ollama and MT5 terminal.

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
- Define health/readiness endpoints for API, database, Redis, model runtime and MT5 terminal.
- Graceful shutdown must stop new cycles, preserve state and reconcile in-flight orders.
- Provide a degraded mode where research/backtesting can run without MT5; execution must remain disabled.

## 7. Technology choices

Use Python 3.11 or a currently supported compatible version after validating MetaTrader5, ML and database dependencies on Windows 11. Pin dependencies. Use LangGraph only where its state/checkpoint semantics add value; keep agent logic independent of the orchestration framework so it can be unit-tested.