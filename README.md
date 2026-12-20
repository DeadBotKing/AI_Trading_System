# AI Trading System

A local-first, multi-agent trading research and demo-execution platform for Windows 11.

## Version 1 scope

- Instruments: `EURUSD`, `XAUUSD`, `BTCUSD` (broker symbol names are configurable).
- Trading terminal: MetaTrader 5.
- Execution: automated **demo-account only** in v1.
- AI inference: local models; no cloud LLM dependency in the trading decision path.
- UI: local web dashboard, initially served at `http://127.0.0.1:<configured-port>`.
- Host: Windows 11.
- Research and evaluation: leakage-free walk-forward testing with point-in-time data access.

## Non-negotiable safety boundary

- Live-money trading is prohibited in v1 and must be disabled in code, configuration, UI and tests.
- Only Agent 7 may submit orders; Agent 8's deterministic risk approval is mandatory.
- No credentials, API keys, broker passwords, account numbers or personal data may be committed.
- This repository is intentionally public by operator decision. Treat all repository contents as public.
- Never expose MT5 or database ports to public networks.

## Documents

1. [Master specification](docs/MASTER_SPECIFICATION.md)
2. [System architecture](docs/SYSTEM_ARCHITECTURE.md)
3. [Agent specifications](docs/AGENTS_SPECIFICATION.md)
4. [Data and database design](docs/DATA_AND_DATABASE.md)
5. [Local AI infrastructure](docs/LOCAL_AI_INFRASTRUCTURE.md)
6. [Trading, execution and risk](docs/TRADING_AND_RISK.md)
7. [Backtesting protocol](docs/BACKTESTING_PROTOCOL.md)
8. [Web dashboard](docs/WEB_DASHBOARD.md)
9. [Windows deployment](docs/WINDOWS_DEPLOYMENT.md)
10. [Arena build instructions](docs/ARENA_BUILD_INSTRUCTIONS.md)
11. [Roadmap and acceptance criteria](docs/ROADMAP_AND_ACCEPTANCE.md)
12. [Master Supervisor & interim assisted-trading mode](docs/MASTER_SUPERVISOR_AND_ASSISTED_MODE.md)
13. [Implementation plan](docs/IMPLEMENTATION_PLAN.md)

## Engineering principles

- Safety before performance; fail closed.
- No look-ahead bias or data leakage.
- No order without valid risk approval and a protective stop loss.
- Agent 9 proposes changes; Agent 10 independently evaluates them; promotion requires operator approval.
- Every model, strategy, configuration, decision and order must be versioned and auditable.
- No unimplemented feature may be represented as complete.

## Development setup

The supported development baseline is Python 3.11–3.13 on Windows 11.

Create and activate a virtual environment, then install the project with development tools:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Run quality checks:

```powershell
python -m pytest
ruff check .
ruff format --check .
mypy
```

Copy `.env.example` to `.env` only for local configuration. Do not put secrets in tracked files.

## Current implementation status

M0 repository foundation is implemented and its Windows CI matrix passed on Python 3.11–3.13. M1 and M2 code are implemented. The M2 Windows unit tests passed on Python 3.11–3.13 and its PostgreSQL migration/trigger job passed in run 50678524598; Ruff lint failed on repository-wide import-order and line-length issues, so the quality gate is not green yet. M3 read-only MT5 adapter, broker metadata/bar persistence helpers and authenticated loopback GET API are implemented with mock tests; M3 CI validation and real target-Windows MT5 validation are pending. No order submission or live trading path is implemented.

## Master Supervisor and interim operating mode

The system includes a cross-cutting Master Supervisor above the ten agents. Until the full system is complete, the operator can supply timestamped MT5 desktop snapshots/exports to ChatGPT for analysis and manually execute any demo trade. ChatGPT and the supervisor do not submit orders or continuously monitor markets.


## PostgreSQL persistence (M2)

PostgreSQL is mandatory for v1; Redis and TimescaleDB are not required. Configure `DATABASE_URL` locally (never commit credentials), install dependencies with `python -m pip install -e ".[dev]"`, then apply schema migrations using `alembic upgrade head`. See `docs/DATA_AND_DATABASE.md` for the M2 schema, point-in-time rules and backup precautions. Do not apply migrations to an existing database without a verified backup.
