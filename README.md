# AI Trading System

A local-first, multi-agent trading research and demo-execution platform for Windows 11.

## Version 1 scope

- Instruments: `EURUSD`, `XAUUSD`, `BTCUSD` (broker symbol names are configurable).
- Trading terminal: MetaTrader 5.
- Execution: automated **demo-account only** in v1.
- AI inference: Unsloth Desktop/Studio serving local models through an OpenAI-compatible API; no paid/cloud LLM dependency in the trading decision path.
- Agent workspace: OpenBot (personal local desktop setup) connected to repository-owned agents through AG-UI; core orchestration and trading safety remain in this repository.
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

0. [Developer handoff — start here](docs/DEVELOPER_HANDOFF.md) — mandatory first-day instructions and handoff boundary.
0. [Developer build manual and handoff guide](docs/DEVELOPER_BUILD_MANUAL.md) — architecture, safety and implementation workflow.
0. [Agent implementation reference](docs/AGENT_IMPLEMENTATION_REFERENCE.md) — source-derived agent service entry points and test map.
0. [API and event contracts](docs/API_AND_EVENT_CONTRACTS.md) — current dashboard, Supervisor and AG-UI route inventory.
0. [Database schema reference](docs/DATABASE_SCHEMA_REFERENCE.md) — ORM tables, persistence boundaries and migration rules.
0. [Operations runbook](docs/OPERATIONS_RUNBOOK.md) — verified setup and existing operator commands.
0. [Test and acceptance matrix](docs/TEST_AND_ACCEPTANCE_MATRIX.md) — requirement-to-source/test/target evidence traceability.
0. [Known issues and decisions](docs/KNOWN_ISSUES_AND_DECISIONS.md) — explicit blockers and binding decisions.
0. [Agent implementation reference](docs/AGENT_IMPLEMENTATION_REFERENCE.md) — source-derived agent service entry points and test map.
0. [API and event contracts](docs/API_AND_EVENT_CONTRACTS.md) — current dashboard, Supervisor and AG-UI route inventory.
0. [Database schema reference](docs/DATABASE_SCHEMA_REFERENCE.md) — ORM tables, persistence boundaries and migration rules.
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

For a source-reconciled repository map, agent-by-agent implementation guidance, safety constraints, development workflow and handoff acceptance criteria, read [docs/DEVELOPER_BUILD_MANUAL.md](docs/DEVELOPER_BUILD_MANUAL.md). The milestone summary below is not a complete inventory of every module currently present; use the completion checklist and source-linked manual for task-level status.

M0–M2 foundations are implemented. M3 includes a read-only MT5 adapter, exact DEMO identity verification, broker contract metadata, quotes, ranged bars, maximum-available-history discovery, bounded idempotent PostgreSQL history ingestion, coverage reporting, and an authenticated loopback-only GET API. M3 CI checks have passed; real broker/terminal validation remains operator-run on the target Windows 11 PC. The adapter exposes no order submission or modification method.

M4 is still in progress. Agent 2 has a quant-v5 implementation with point-in-time feature calculations, market-structure diagnostics and immutable feature/snapshot persistence. Agent 3 now has a TOML registry of free official RSS sources, allowlisted batch collection and a one-shot scheduler-friendly CLI; Forex Factory remains manual-reference-only pending permitted automated access. CI validates the current implemented scopes, but M4 is not complete: Agents 01–04 still require full acceptance-matrix reconciliation, and target-Windows MT5/local-model commissioning plus news-source approval remain open.

## Master Supervisor and interim operating mode

The system includes a cross-cutting Master Supervisor above the ten agents. Until the full system is complete, the operator can supply timestamped MT5 desktop snapshots/exports to ChatGPT for analysis and manually execute any demo trade. ChatGPT and the supervisor do not submit orders or continuously monitor markets.


## PostgreSQL persistence (M2)

PostgreSQL is mandatory for v1; Redis and TimescaleDB are not required. Configure `DATABASE_URL` locally (never commit credentials), install dependencies with `python -m pip install -e ".[dev]"`, then apply schema migrations using `alembic upgrade head`. See `docs/DATA_AND_DATABASE.md` for the M2 schema, point-in-time rules and backup precautions. Do not apply migrations to an existing database without a verified backup.


## MT5 read-only bridge (M3)

Install the Windows-only MT5 Python package in the project virtual environment with `python -m pip install MetaTrader5`. Open the MetaTrader 5 terminal and log in manually to the configured demo account. Set `MT5_DEMO_LOGIN`, `MT5_DEMO_SERVER` and, if needed, `MT5_TERMINAL_PATH` in the local `.env`; do not store the broker password there.

Run the connection and symbol check:

```powershell
python -m scripts.mt5_readonly_doctor
python -m scripts.mt5_readonly_doctor --symbol EURUSD --timeframe H1 --max-bars 2000000
```

Before history synchronization, configure PostgreSQL and apply migrations with `alembic upgrade head`. Then import the maximum history currently exposed by MT5 for the configured symbols/timeframes:

```powershell
python -m scripts.mt5_history_sync --symbols EURUSD,XAUUSD,BTCUSD --timeframes M1,M5,M15,M30,H1,H4,D1,W1 --max-bars 2000000
```

The command records a latest quote snapshot per symbol, then reports returned/inserted/duplicate/rejected bars, oldest/newest timestamps, quality-flagged bars, gap candidates and whether a terminal/request limit was reached. Gap candidates can represent weekends or broker trading sessions; they are not automatically classified as missing data. If the limit is reached, raise the terminal's **Max. bars in chart** setting and rerun. The adapter never fabricates history or silently supplements another data provider.

To run the optional local API, set a random `MT5_READ_API_TOKEN` of at least 32 characters and run `python -m scripts.mt5_read_api`. The server rejects non-loopback binds and accepts only authenticated GET requests. It has no order endpoint.


Export previously ingested bars to CSV without reconnecting to MT5:

```powershell
python -m scripts.mt5_history_export --symbol EURUSD --timeframe M5 --output exports\eurusd_m5.csv
```

The exporter streams rows from PostgreSQL, preserves UTC timestamps, real/tick volume, spread and quality flags, and refuses to overwrite an existing file unless `--overwrite` is supplied.
