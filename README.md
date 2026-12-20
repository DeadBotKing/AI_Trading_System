# AI Trading System

A local-first, multi-agent trading research and demo-execution platform for Windows 11.

## Version 1 scope

- Instruments: `EURUSD`, `XAUUSD`, `BTCUSD` (broker symbol names must be configurable).
- Trading terminal: MetaTrader 5.
- Execution: automated **demo-account only** in v1.
- AI inference: local models; no cloud LLM dependency for trading decisions.
- UI: local web dashboard, initially served at `http://127.0.0.1:<configured-port>`.
- Host: Windows 11.
- Research and evaluation: leakage-free walk-forward testing with point-in-time data access.

## Important safety boundary

This repository contains specifications, not a guarantee of profitability. The system must never connect to a live account in v1. Live trading must be disabled in code, configuration, UI, and tests. No credentials, API keys, broker passwords, account numbers, or personal data may be committed. Keep this repository private before adding sensitive implementation details or operational configuration.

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
12. [Master Supervisor & interim assisted-trading mode](docs/MASTER_SUPERVISOR_AND_ASSISTED_MODE.md)

## Non-negotiable engineering principles

- Safety before performance; fail closed.
- No look-ahead bias or data leakage.
- No order without a valid risk approval and protective stop loss.
- Agent 7 is the only component permitted to submit orders.
- Agent 9 may propose and validate changes but cannot silently modify active strategies.
- Agent 10 owns independent evaluation and must preserve an untouched final test set.
- Every model, strategy, configuration, decision and order must be versioned and auditable.
- No unimplemented feature may be represented as complete.

## Status

Documentation baseline only. Implementation has not yet been generated or validated.

## Master Supervisor and interim operating mode

The system includes a cross-cutting Master Supervisor above the ten agents, with immutable pre/post-outcome reviews, evidence-backed diagnostics and human-gated improvement recommendations. Until the full system is complete, the operator can supply MT5 desktop snapshots to ChatGPT for analysis and manually execute any demo trade. ChatGPT and the supervisor do not submit orders. See the dedicated specification.


## Master Supervisor and interim operating mode

The system includes a cross-cutting Master Supervisor above the ten agents, with immutable pre/post-outcome reviews, evidence-backed diagnostics and human-gated improvement recommendations. Until the full system is complete, the operator can supply MT5 desktop snapshots to ChatGPT for analysis and manually execute any demo trade. ChatGPT and the supervisor do not submit orders. See the dedicated specification.
