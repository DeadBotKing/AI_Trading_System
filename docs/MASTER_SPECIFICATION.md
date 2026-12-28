# Master Product & Technical Specification

**Project:** AI Trading System  
**Specification version:** 1.0-draft  
**Status:** Approved scope baseline; detailed implementation decisions remain subject to review.

## 1. Product objective

Build a modular, auditable, local-first multi-agent system that collects market and news data, performs quantitative and news analysis, forecasts price behaviour, proposes trading decisions, controls portfolio risk, executes trades on a MetaTrader 5 demo account, and evaluates its own performance using leakage-free historical simulation.

The objective is engineering research and controlled demo validation. Profitability is not assumed or guaranteed.

## 2. Approved v1 scope

| Area | Decision |
|---|---|
| Host OS | Windows 11 |
| Runtime | Local machine |
| Instruments | EURUSD, XAUUSD, BTCUSD |
| Broker integration | MetaTrader 5 terminal and Python integration |
| Account | Demo only |
| Execution | Automated, but only after risk approval |
| LLM | Local inference |
| UI | Local web dashboard |
| Language | Python for backend and agents |
| Orchestration | Custom persisted finite state machine (FSM), with an orchestration port for future alternatives |
| Relational/time-series storage | Native PostgreSQL; TimescaleDB is optional and only after a concrete need and verified Windows deployment path |
| Cache/queue | PostgreSQL-backed durable queue and in-process scheduler; no Redis dependency in v1 |
| API | FastAPI |
| Model serving | Unsloth Desktop/Studio local OpenAI-compatible API behind a provider/runtime abstraction; no Ollama dependency and no cloud LLM fallback in the trading decision path |
| Quantitative forecasting | Statistical/rule-based methods are transparent baselines only; evaluate suitable ML/DL and local-model methods against them with leakage-free out-of-sample evidence. No single model family is mandated as the final forecaster |

Statistical and rules-based forecasts are baselines, not the final intelligence ceiling. Agent 05 must compare candidate methods on the same point-in-time datasets and preserve uncertainty/abstention; no ML/DL/LLM method is accepted without independent out-of-sample evidence. Agent 06's LLM-assisted assessment may explain but cannot override deterministic decision/risk controls.\n\nBroker symbol names, contract specifications, trading sessions, commissions, swaps, volume constraints, and filling modes must be discovered from the connected demo terminal and stored as broker-specific metadata. Do not assume the symbols are exactly the names listed above.

## 3. Out of scope for v1

- Live-money trading, deposits, withdrawals or live-account credentials.
- Any promise or target of guaranteed returns.
- Unattended strategy self-modification or self-deployment.
- Automatic fine-tuning of the LLM from raw trading outcomes.
- High-frequency/latency-sensitive execution.
- Multi-broker execution unless explicitly approved later.
- Cloud LLM inference in the decision path.

The code must include an explicit live-trading prohibition, not merely a UI warning.

## 4. System-level workflow

1. Agent 1 obtains market data and broker metadata.
2. Agent 3 obtains timestamped news from approved sources.
3. Agent 2 computes quantitative features and market regime.
4. Agent 4 classifies and scores news.
5. Agent 5 produces calibrated forecasts and uncertainty estimates.
6. Agent 6 creates a trade proposal or returns HOLD/NO_TRADE.
7. Agent 8 independently approves, sizes, rejects or blocks the proposal.
8. Agent 7 validates the terminal/account/order constraints and submits an order to the demo account.
9. Agent 10 evaluates the complete system and each agent independently.
10. Agent 9 researches improvements, analyses closed trades, and creates versioned candidate changes for testing. It cannot bypass Agent 10 or alter production configuration directly.

Orchestration must enforce dependencies, timeouts, retries, idempotency and cancellation. A missing or stale critical input must result in NO_TRADE.

## 5. Agent interface contract

All agent-to-agent communication must use validated, versioned schemas (Pydantic models). Every message must include:
- `schema_version`
- `message_id`
- `correlation_id`
- `agent_id`
- `created_at_utc`
- `instrument`, when applicable
- `timeframe`, when applicable
- `data_as_of_utc`
- `model_version` and/or `strategy_version`, when applicable
- `confidence` with a documented meaning, or null
- `warnings` and `provenance`

Use explicit enums, decimal-safe monetary values, UTC timestamps, validation constraints and documented units. Never use free-form LLM text as an executable order instruction.

## 6. Local-first and security requirements

- Market/news retrieval may use the internet; inference, orchestration, database, risk checks and dashboard run locally.
- Bind the dashboard/API to loopback by default; require username/password authentication; LAN access is disabled unless explicitly enabled and secured.
- Secrets belong in environment variables or Windows Credential Manager; never in source control.
- Apply least privilege, dependency pinning, input validation, structured logs and audit trails.
- Do not expose MT5 or database ports to public networks.
- Provide a kill switch that blocks new orders immediately and supports safe shutdown.
- If the terminal, data feed, database, risk service or clock is unhealthy, fail closed.

## 7. Data integrity and point-in-time rules

Historical simulation must reconstruct exactly what was knowable at each decision time:
- Market bars/ticks are available only after their recorded availability time.
- News uses publication time and ingestion time separately; late-arriving news cannot be backdated into a simulation.
- Feature calculations must use only past and current observations.
- Train/validation/test splits are chronological.
- Use walk-forward evaluation; no random shuffle for time series.
- Preserve a final holdout period that Agent 9 cannot inspect during research or tuning.
- Persist dataset versions, query parameters, feature versions and evaluation seeds.

## 8. Execution safety

Only Agent 7 may call MT5 order submission methods. Agent 8 must issue a short-lived, single-use risk approval token tied to the exact proposal hash, account, symbol, volume, stop loss, take profit and expiry. Agent 7 revalidates all constraints immediately before submission.

Every order requires:
- Demo-account identity confirmation.
- Fresh quote and acceptable spread/slippage.
- Valid symbol and market session.
- Broker-compliant volume, price precision, stops and filling mode.
- Sufficient free margin.
- Protective stop loss, unless a separately reviewed instrument-specific rule explicitly disallows the trade (v1 default: reject).
- Idempotency key and duplicate-order protection.

## 9. Observability and auditability

Record every input snapshot, feature set, forecast, decision, risk result, order request, broker response, fill, error, configuration version and model version. Logs must be structured and must not contain secrets.

## 10. Completion definition

The product is not complete until the acceptance criteria in `ROADMAP_AND_ACCEPTANCE.md` pass on the target Windows 11 environment. A successful code generation run is not equivalent to successful installation, broker connectivity, backtesting or demo execution.

## 11. Operator-approved implementation decisions (2026-12-18)

The following decisions supplement and, where applicable, supersede earlier alternatives in this document. The detailed binding record is in `docs/IMPLEMENTATION_PLAN.md` §§B.14–B.21.

- **Orchestration:** use a custom persisted FSM with PostgreSQL checkpoints, idempotency keys and reconciliation before retrying any uncertain MT5 submission. Keep an orchestration port for future migration.
- **Database and queue:** native PostgreSQL is the v1 primary database. Use a PostgreSQL-backed durable queue and in-process scheduler. Redis is not a v1 dependency. TimescaleDB remains optional and must have a demonstrated need and verified Windows deployment path.
- **Local AI:** CPU inference is the required baseline. GPU acceleration is optional and must be capability-checked and benchmarked. Keep agents independent of vendor-specific accelerator libraries.
- **Shared inference:** ten logically independent agents use a shared local model-serving layer by default. Model reuse, bounded concurrency and queued requests must respect measured CPU/RAM limits; shared serving does not merge agent state or permissions.
- **Dashboard:** username/password authentication; loopback-only by default; LAN disabled unless explicitly enabled with appropriate controls. Never store plaintext passwords.
- **Backtest history:** target at least three years. If less is retrievable from the selected MT5 broker, use the maximum usable broker history and report actual coverage and limitations. Do not fabricate or silently merge external data.
- **Delivery and updates:** ship as an installable Windows 11 application with incremental, failure-safe updates. Preserve user data/configuration/secrets; back up before schema migration; verify packages; support recovery/rollback; update only in a safe maintenance state.

These are planning requirements. They do not by themselves authorize implementation or live trading.

## 12. Master Supervisor and operator-assisted interim mode

The product includes a cross-cutting **Master Supervisor** above (but not counted among) the ten logical agents. It freezes pre-outcome decision packets, performs advisory pre-trade quality review, performs separate post-outcome diagnosis, identifies recurring agent faults, and sends evidence-backed candidate requests to Agent 9 for independent Agent 10 evaluation. It has no order, risk-approval, active-configuration or promotion authority. Agent 8 remains the deterministic risk authority; Agent 7 remains the sole MT5 order submitter; human approval is mandatory for candidate promotion.

Until the full system is complete, the supported operating mode is **Operator-Assisted Analysis**: MT5 runs on the operator's Windows computer; the operator supplies timestamped chart/data snapshots to ChatGPT; ChatGPT returns structured analysis and NO_TRADE where appropriate; the operator independently verifies conditions and manually places/manages any demo order. Analysis inputs, outputs and later outcomes are journaled using the same canonical schemas as agent decisions. This is user-triggered, not continuous background monitoring, and does not imply direct access to localhost or MT5.

See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md). These requirements do not expand the existing M0-only implementation authorization.
