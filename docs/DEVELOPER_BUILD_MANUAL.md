# Developer Build Manual — AI Trading System

**Document type:** Developer handoff and implementation manual  
**Repository:** DeadBotKing/AI_Trading_System  
**Canonical branch:** main (single active development branch)  
**Source baseline refreshed:** 03d2a91d820ea564d2007c60d8bc42ab6168e0de  
**Last repository inspection:** 2026-12-27  
**Status:** Initial source-reconciled handoff manual; this is not a declaration that the product is complete.

> This document is the entry point for a developer who has never seen this project. It explains the product, safety boundaries, repository map, environment, implementation workflow and definition of done. Detailed domain requirements remain in the focused specifications. Actual behavior is determined by the checked-out source, migrations and tests. Where documents disagree, stop and resolve the discrepancy rather than guessing.

---

## 0. How to use this manual

### 0.1 Required reading order

Before changing code, read:

1. [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md) — first-day instructions and handoff status.
2. This manual.
3. README.md — scope, current summary and setup.
4. MASTER_SPECIFICATION.md — approved product behavior and constraints.
5. SYSTEM_ARCHITECTURE.md — layers and component boundaries.
6. AGENTS_SPECIFICATION.md — ten-agent responsibilities and contracts.
7. DATA_AND_DATABASE.md — persistence, transactions and point-in-time rules.
8. TRADING_AND_RISK.md — risk and demo-execution rules.
9. BACKTESTING_PROTOCOL.md — sequential reveal and leakage prevention.
10. LOCAL_AI_INFRASTRUCTURE.md — local inference requirements.
11. ROADMAP_AND_ACCEPTANCE.md and PROJECT_COMPLETION_CHECKLIST.md — delivery gates and evidence.
12. The focused document and source/tests for the component being changed.

IMPLEMENTATION_PLAN.md contains historical review notes and later decisions. Do not treat every early statement as current. Read its revision notes and latest implementation sections, then compare them with source and the checklist.

### 0.2 Source-of-truth hierarchy

When information differs, use this order:

1. Explicit operator-approved product and safety decisions in current specifications and later approved decision records.
2. Current executable source code, database migrations and tests for what is implemented.
3. Current focused technical specifications for intended behavior not yet implemented.
4. PROJECT_COMPLETION_CHECKLIST.md for audited completion state and evidence.
5. Historical sections of IMPLEMENTATION_PLAN.md, which may describe superseded repository states.

An unchecked checklist item means it has not yet been verified against required evidence; it does not prove that no code exists. A checked box is not a substitute for reading its evidence. Never mark work complete because a module, class, document heading or test file exists.

### 0.3 Working agreement

- Work on main; inspect its latest commit before every write. Do not create another development branch.
- Do not delete or merge archival branches without explicit operator approval.
- Complete tasks end-to-end: implementation, tests, documentation, migration if needed, checklist evidence and CI.
- Do not invent interfaces, settings, database fields, model behavior or acceptance results. Inspect implementation first.
- Do not weaken safety checks, tests, typing, lint or CI to make a build pass.
- Never commit .env, credentials, broker passwords, account numbers, tokens, local database files, model weights, logs or personal data.
- Never claim target-machine commissioning based only on CI.
- Every change report identifies chapter/subchapter, files, tests, acceptance evidence and remaining limitations.

---

## 1. Product definition and immutable constraints

### 1.1 Product objective

A local-first Windows 11 multi-agent research and demo-trading platform. It collects broker market data and approved news, derives quantitative features, interprets news using a local model, forecasts market behavior, produces trade proposals or abstentions, independently checks portfolio risk, and — only after the required approval gate — may submit orders to an MT5 demo account. It evaluates the system through point-in-time walk-forward simulation and supports evidence-based research improvements.

Profitability is not promised or assumed. Backtest and demo results do not establish future returns.

### 1.2 V1 scope

- Host: Windows 11 workstation.
- Instruments in the product baseline: EURUSD, XAUUSD and BTCUSD; actual broker symbols are discovered/configured and may contain suffixes.
- Broker interface: MetaTrader 5.
- Account: demo only.
- Backend and agents: Python.
- Database: PostgreSQL. Redis is not a v1 dependency; TimescaleDB is optional only after demonstrated need and a verified Windows deployment path.
- API: FastAPI for local workspace/API components.
- Local inference: Unsloth Desktop/Studio through an OpenAI-compatible local API adapter. The application remains runtime-neutral behind its own provider interface.
- UI: local web dashboard, loopback-only by default.
- Evaluation: chronological point-in-time walk-forward; future information must never reach the agent under evaluation.
- OpenBot/AG-UI is an optional presentation/integration layer, not a trading authority.

### 1.3 Hard safety rules

1. Live-money trading is prohibited in v1. The application must fail closed if an account cannot be positively verified as demo.
2. The current MT5 data bridge is read-only. Do not add order submission to the data collector.
3. Only Agent 07 may submit orders. No dashboard, supervisor, LLM or other agent may call broker order-submission APIs.
4. Agent 08 is the independent deterministic risk authority. A valid, unexpired, single-use approval must be bound to the exact order payload before Agent 07 proceeds.
5. Agent 07 execution remains disabled until the explicit M8/operator authorization gate and target-demo acceptance are completed. Existing execution modules/tests do not constitute permission to enable execution.
6. Orders require a protective stop loss by default, fresh quotes, current broker metadata, valid volume/price/stops, margin checks, idempotency and reconciliation of uncertain submissions.
7. Never blind-retry an MT5 submission timeout. Reconcile orders, deals and positions first.
8. Missing, stale, malformed or contradictory critical inputs result in HOLD/NO_TRADE or rejection.
9. Agent 09 may propose candidate improvements but cannot change active strategies, model aliases, risk limits or production configuration.
10. Agent 10 independently evaluates candidates. Human approval is required for promotion.
11. The final holdout is not available for research or tuning.
12. The Master Supervisor is advisory. It cannot authorize risk, submit/modify orders, alter active limits or bypass Agent 08/07.
13. Secrets stay outside Git. Do not expose MT5 or PostgreSQL ports to public networks.

Before touching execution, risk, account state, credentials or deployment, reread MASTER_SPECIFICATION.md, TRADING_AND_RISK.md and the relevant checklist gate.

---

## 2. Repository map — actual paths at the baseline commit

The source tree and documentation inventory were refreshed against main at the source baseline above. This map reflects actual paths, not a proposed future layout.

### 2.1 Application layers

| Path | Responsibility | Developer rule |
|---|---|---|
| app/domain/contracts.py, enums.py, hashing.py | Shared typed contracts, enums and canonical hashing | Version schemas deliberately; preserve compatibility tests. |
| app/core/settings.py, safety.py | Configuration and global safety primitives | Validate configuration; default to safe/disabled behavior. |
| app/data/db.py, models.py, repositories.py, unit_of_work.py | SQLAlchemy persistence and transaction boundaries | Keep DB concerns out of agent logic; preserve transaction semantics. |
| app/data/point_in_time.py, snapshots.py, quality.py | As-of selection, immutable snapshots and quality checks | Historical consumers must not bypass point-in-time access. |
| app/data/queue.py, checkpoint_store.py | Durable jobs and orchestration checkpoints | Preserve idempotency and restart/reconciliation behavior. |
| app/orchestration/state_machine.py | Persisted workflow/state transitions | Add explicit legal transitions; do not hide side effects inside state changes. |
| app/adapters/mt5/ | MT5 client, read API and execution adapter boundary | Only this adapter layer imports MetaTrader5; only Agent 07 submits orders. |
| app/adapters/llm/ | Local OpenAI-compatible model provider | Provider failures are explicit; no cloud fallback. |
| app/services/broker_time.py, mt5_data_bridge.py | Broker-time normalization and MT5 data boundary | Preserve broker timestamp provenance and UTC conversion rules. |
| app/dashboard/ | Local dashboard authentication, queries and static UI | Dashboard is not an execution authority and must not write directly to DB. |
| app/agent_workspace/ | Supervisor/operator workspace and AG-UI integration | Advisory and capability-scoped only. |

### 2.2 Agent implementation map and focused tests

| Agent | Actual implementation paths | Main test paths |
|---|---|---|
| 01 Market Data | app/agents/agent_01_market_data/collector.py; MT5 adapter; app/services/mt5_data_bridge.py | test_mt5_read_only.py, test_mt5_read_api.py, test_agents_m4.py, PostgreSQL tests |
| 02 Quant Analysis | app/agents/agent_02_quant_analysis/indicators.py, service.py | test_quant_analysis_service.py, test_ichimoku_features.py, test_point_in_time.py |
| 03 News Collector | app/agents/agent_03_news_collector/{rss,service,runner,health,registry}.py; config/news_sources.toml | test_agents_m4.py, test_agent_03_runner_fault_isolation.py, test_postgres_migrations.py |
| 04 News Intelligence | app/agents/agent_04_news_intelligence/{analysis,factory,service}.py; app/adapters/llm/ | test_agents_m4.py, test_local_llm_provider.py, test_local_llm_factory.py |
| 05 Forecasting | app/agents/agent_05_forecasting/{baseline,statistical,local_model,calibration,factory,repository}.py | test_agent_05_forecasting.py, test_agent_05_statistical.py, test_agent_05_calibration.py, test_agent_05_local_model.py, test_forecast_repository.py |
| 06 Decision | app/agents/agent_06_decision/{engine,pipeline,proposal,scenario_consensus,local_assessment,repository,factory}.py | test_agent_06_decision.py, test_agent_06_proposal.py, test_agent_06_local_assessment.py, test_agent_06_scenario_consensus.py, test_agent_05_06_pipeline.py |
| 07 Execution | app/agents/agent_07_execution/service.py; app/adapters/mt5/execution.py | test_agent_07_execution.py, test_mt5_execution.py |
| 08 Portfolio/Risk | app/agents/agent_08_risk_portfolio/{account_state,risk,approval,service}.py | test_agent_08_risk_account_state.py, test_agent_08_risk_portfolio.py, PostgreSQL tests |
| 09 Research/Learning | app/agents/agent_09_research_learning/{factory,generator,service}.py | test_agent_09_candidate_generator.py, test_agent_09_research_learning.py |
| 10 Evaluation | app/agents/agent_10_testing_evaluation/{simulation,walk_forward}.py; app/backtesting/ | test_agent_10_simulation.py, test_agent_10_walk_forward.py |
| Master Supervisor | app/agent_workspace/{supervisor,reviews,web_research,server,agui}.py | test_master_supervisor.py, test_supervisor_structured_reviews.py, test_agui_workspace.py |

The presence of source and tests does not establish full product acceptance. Consult the current checklist and distinguish mocked integration from real target-machine acceptance.

### 2.3 Scripts and operator entry points

Actual scripts at the baseline:

- scripts/mt5_readonly_doctor.py — read-only terminal/account/symbol diagnostics.
- scripts/mt5_history_sync.py — bounded history ingestion to PostgreSQL.
- scripts/mt5_history_export.py — export persisted market history.
- scripts/mt5_read_api.py — optional authenticated loopback read API.
- scripts/news_collect.py — news collection CLI.
- scripts/news_intelligence_analyze.py — news analysis CLI.
- scripts/quant_analysis_report.py — quantitative analysis report.
- scripts/run_forecast_cycle.py — forecast/decision cycle entry point.
- scripts/agent_decision_report.py — decision reporting.
- scripts/run_operator_workspace.py — operator workspace startup.
- scripts/create_dashboard_password_hash.py — dashboard password verifier generation.

Do not promise a script unless it exists in the checked-out tree. Deployment documents describe desired installer/doctor/start/stop scripts that are not all present in the baseline.

---

## 3. Agent contracts and implementation instructions

### 3.1 Common rules for every agent

Every agent must:
- Have a narrow responsibility and explicit input/output contract.
- Validate external and inter-agent input using typed schemas.
- Preserve schema version, message/correlation identity, agent identity, UTC creation time, as-of time, instrument/timeframe where applicable, provenance, warnings and model/strategy version where applicable.
- Treat freshness, completeness and provenance as first-class validation inputs.
- Return structured abstention/rejection when evidence is missing; never fabricate data.
- Avoid mutable global state and direct access to another agent's private implementation.
- Persist immutable decisions/snapshots where required.
- Emit structured, secret-safe logs.
- Have unit, negative, boundary and relevant persistence/integration tests.
- Be independently testable without a live broker or local LLM; use fakes/mocks at external boundaries.
- Never convert free-form model text directly into an executable instruction.

### 3.2 Agent 01 — Market Data Collector

**Purpose:** obtain broker metadata, quotes, ticks/bars and historical coverage from MT5 while preserving source-time and availability provenance.

**Implementation sequence:**
1. Inspect app/adapters/mt5/client.py, read_api.py, app/services/broker_time.py, mt5_data_bridge.py and the collector.
2. Keep broker I/O outside caller-owned DB transactions. Fetch and validate the complete batch before persistence.
3. Validate broker symbol, instrument, timeframe, requested limit, chronological ordering, uniqueness and UTC-aware timestamps at fetch and persistence boundaries.
4. Exclude forming bars from closed-bar analysis; preserve broker/source/receive/availability timestamps.
5. Treat gaps as candidates requiring session-aware interpretation; do not fabricate or silently merge third-party history.
6. Preserve append-only revisions, audit lifecycle and idempotent retry behavior.
7. Test terminal unavailable, wrong account, wrong symbol, partial fetch, malformed batch, duplicate/out-of-order bars, DB failure, restart and concurrent ingestion.

**Acceptance:** read-only demo identity verification; real terminal discovery and restart/reconnect commissioning on target Windows; verified symbol/timeframe coverage and maximum history behavior; PostgreSQL persistence/rollback tests; no order-submission capability in the data collector.

### 3.3 Agent 02 — Quantitative Analysis

**Purpose:** calculate deterministic, reproducible technical features and market regime using only data visible at the requested as-of time.

**Implementation sequence:**
1. Read indicators.py, service.py, point-in-time query contracts and Ichimoku tests.
2. Define indicator parameters, warm-up lengths, NaN/missing-data behavior and timeframe policy in code and docs.
3. Select only closed/available bars at as_of_utc; preserve snapshot/query-spec versioning and content hashes.
4. Keep indicators deterministic; do not represent indicator values as calibrated probabilities.
5. Explain trend/regime, volatility, structure, support/resistance and quality warnings in reports.
6. Test mathematical reference values, warm-up boundaries, flat/rising/falling data, gaps, revisions, as-of replay and future-data independence.

**Acceptance:** reproducibility from immutable input snapshot; PostgreSQL idempotency/immutability tests; no future-data dependence; explainable reports. Existing checklist evidence marks core Agent 02 analysis verified complete, but later changes still require regression tests.

### 3.4 Agent 03 — News Collector

**Purpose:** ingest permitted news feeds with immutable identity, source provenance and publication/ingestion timestamps.

**Implementation sequence:**
1. Inspect rss.py, service.py, runner.py, health.py, registry.py and config/news_sources.toml.
2. Do not add a feed until its terms, permitted automation, rate limit and host are reviewed and operator-approved.
3. Enforce HTTPS, exact host allowlists, safe redirects, bounded response size, XML entity/DTD defenses and parser limits.
4. Require stable article identity; deduplicate and preserve append-only article revisions/corrections.
5. Keep publication time separate from retrieval/ingestion time. Late arrivals must not be visible to earlier historical decisions.
6. Fetch and parse before persistence; preserve transaction and audit lifecycle.
7. Apply per-host rate limiting and never shorten Retry-After. Defer long delays rather than retry early.
8. Test malformed-feed isolation, Atom alternate-link handling, DTD/encoding attacks, retry exhaustion, host sharing, concurrent revisions and DB rollback.

**Acceptance:** automated tests and PostgreSQL revision/concurrency tests; operator approval of every production feed remains an external gate. Checklist currently records source allowlist approval as blocked, although substantial collector code is implemented.

### 3.5 Agent 04 — News Intelligence

**Purpose:** extract structured, evidence-backed semantic assessments from collected news using the local model adapter.

**Implementation sequence:**
1. Inspect analysis.py, factory.py, service.py, provider protocols and openai_compatible.py.
2. Keep provider-facing semantic output separate from application-owned persisted provenance.
3. Validate controlled taxonomies, aliases, evidence spans, instrument/ticker tokens, event category, impact horizon, sentiment and direction.
4. Derive confidence from uncertainty according to the current schema; do not trust provider-supplied calibration or source-reliability claims.
5. Preserve immutable assessment records and cache schema-version behavior; old schema cache must be reanalyzed when required.
6. Bound request time and response size. Local model unavailability or invalid JSON produces explicit unavailable/abstain behavior; never use cloud fallback.
7. Test malformed/oversized response, schema drift, missing evidence, unsupported taxonomy, cache upgrade, provenance exclusion and PostgreSQL immutability.

**Open acceptance:** target Unsloth runtime health, model identity, latency, structured-output reliability and quality; canonical mapping of extracted symbols to configured instruments/broker aliases; semantic calibration thresholds. Schema/CI success is not model-quality acceptance.

### 3.6 Agent 05 — Forecasting

**Purpose:** produce versioned, horizon-specific forecasts and uncertainty using point-in-time features, baseline/statistical models and justified ML/local-model components.

**Implementation sequence:**
1. Inspect all modules under app/agents/agent_05_forecasting/, the Agent 05/06 pipeline document and forecast repository.
2. Define forecast contract: instrument, timeframe, as-of time, horizon, direction/scenario, expected range/quantiles, uncertainty, invalidation, feature snapshot, model version and warnings.
3. Establish naive/baseline forecasts first; measure incremental out-of-sample benefit before adding complexity.
4. Enforce minimum sample/warm-up, stale-data and irregular-cadence gates. Missing/low-quality inputs must not produce a confident forecast.
5. Incorporate news only by publication and ingestion visibility at historical decision time.
6. Persist immutable forecast provenance and freeze forecasts before outcome reveal in backtests.
7. Evaluate MAE/RMSE, directional accuracy, interval coverage/width and calibration; segment by symbol, timeframe, horizon and regime.
8. Test future-data independence, training cutoff, calibration, persistence and deterministic replay.

**Important:** baseline/statistical/local-model/calibration modules and tests exist, but the checklist leaves forecast acceptance tasks unaudited/open. Do not assume complete forecasting product from module presence.

### 3.7 Agent 06 — Trading Decision

**Purpose:** transform validated quantitative, news and forecast evidence into a trade proposal or explicit NO_TRADE.

**Implementation sequence:**
1. Inspect engine.py, pipeline.py, proposal.py, scenario_consensus.py, local_assessment.py and repository.
2. Require fresh, compatible, provenance-bearing Agent 02/04/05 inputs.
3. Define BUY, SELL and NO_TRADE as typed states with deterministic conflict/abstention rules.
4. Record entry rationale, invalidation, expiry, proposed entry/SL/TP, evidence references, model/strategy/config versions and warnings.
5. Do not calculate final portfolio sizing or approve risk; that belongs to Agent 08.
6. Do not call MT5 or submit orders.
7. Test stale/missing inputs, conflicting scenarios, duplicate proposals, invalid RR, expiry, schema mismatch and immutable persistence.

**Important:** decision modules and tests exist, but the checklist's full Agent 06 acceptance matrix remains open/unaudited. Reconcile against actual code and evidence before marking complete.

### 3.8 Agent 08 — Portfolio and Risk

**Purpose:** independent deterministic portfolio-state and risk gate.

**Implementation sequence:**
1. Inspect account_state.py, risk.py, approval.py and service.py.
2. Use broker contract metadata, account currency, tick size/value, contract size, volume constraints, conversion rates, open positions and pending orders.
3. Use decimal-safe calculations for money/volume and reject missing or stale required metadata.
4. Enforce per-trade, aggregate exposure, daily loss, drawdown, concentration, concurrency and margin limits atomically.
5. Issue a short-lived, single-use approval bound to exact account, proposal/order payload hash, symbol, side, volume, SL/TP and expiry.
6. Consume/reject replayed, expired, mismatched or already-used approvals.
7. Never rely on LLM confidence to authorize risk.
8. Test boundaries, precision, FX conversion, concurrent requests, stale state, replay, payload tampering and DB transaction behavior.

**Important:** code exists, but broad risk acceptance tasks remain open in the checklist. Migration 0005 is not proof of target-account portfolio acceptance.

### 3.9 Agent 07 — Execution

**Purpose:** sole and tightly gated MT5 demo order submitter, after explicit operator authorization.

**Implementation sequence:**
1. Do not activate execution before the M8/operator gate is explicitly completed.
2. Inspect app/agents/agent_07_execution/service.py and app/adapters/mt5/execution.py.
3. Require valid Agent 06 proposal and unused Agent 08 approval.
4. Immediately revalidate demo identity, kill switch, proposal expiry, approval binding, fresh quote, spread, session, symbol metadata, volume, price precision, stops, SL/TP, margin and idempotency.
5. Run broker OrderCheck before submission.
6. Persist intent/state before external side effects.
7. On timeout/unknown result, reconcile MT5 orders/deals/positions before any retry.
8. Verify protective SL placement and audit full lifecycle.
9. Test reject, partial fill, timeout, duplicate, disconnect, uncertain submission, restart and reconciliation using mocks first.
10. Only then perform operator-supervised target demo acceptance. Live account tests are prohibited.

### 3.10 Agent 09 — Research and Learning

**Purpose:** analyze outcomes and create versioned improvement candidates without directly activating changes.

**Implementation sequence:**
1. Inspect factory.py, generator.py and service.py.
2. Ingest frozen forecasts/decisions and later outcomes with provenance.
3. Analyze winning and losing trades; attribute causes to data, features, forecast, decision, risk, execution or costs.
4. Separate facts, hypotheses and recommendations.
5. Create reproducible candidate artifacts with hashes, evidence, versions and rollback references.
6. Never write active aliases, production settings, risk limits or live configuration.
7. Route each candidate to Agent 10 for independent evaluation; require human approval before promotion.
8. Test no-leakage, reproducibility, candidate immutability and permission boundaries.

### 3.11 Agent 10 — Testing and Evaluation

**Purpose:** independently evaluate agents and the full pipeline with sequential point-in-time reveal.

**Implementation sequence:**
1. Inspect simulation.py, walk_forward.py and BACKTESTING_PROTOCOL.md.
2. Build chronological folds and a strict as-of service. Agents receive only information available at each checkpoint.
3. Freeze/hash predictions and decisions before revealing subsequent outcomes to the scoring/simulation process.
4. Keep evaluator-only future outcome access separate from agent-facing data access and permissions.
5. Seal the final holdout from Agent 09 and all tuning workflows.
6. Simulate realistic broker constraints and costs: bid/ask, commission, spread, slippage, swap, contract specifications, sessions, volume, stop distance, margin and non-executable trades.
7. Report trade counts, starting/ending balance, equity curve, net P&L, drawdown, expectancy, win rate, profit factor and risk-adjusted metrics with assumptions.
8. Run leakage tests for bars, news timestamps, revisions, features, labels, normalization and model fitting.
9. Compare candidates on identical folds and preserve reproducibility metadata.

The reference $100 scenario is a reporting scenario, not a target return or evidence of profitability. Never fabricate results or present illustrative output as measured performance.

### 3.12 Master Supervisor

The supervisor is a cross-cutting advisory service, not an eleventh trading agent. Inspect app/agent_workspace/supervisor.py, reviews.py, web_research.py and MASTER_SUPERVISOR_AND_ASSISTED_MODE.md.

It may freeze/review decision packets, identify evidence-backed issues and route candidate requests to Agent 09. It may not approve risk, issue or consume risk tokens, submit/modify/cancel/close orders, alter active model/strategy aliases or modify risk limits. Keep it outside the execution critical path. Test permission boundaries as carefully as review quality.

---

## 4. Database and migrations

### 4.1 Rules

- PostgreSQL is mandatory for v1.
- Use SQLAlchemy models/repositories and Unit of Work boundaries; agents must not embed ad-hoc SQL across business logic.
- Every schema change requires a versioned Alembic migration under migrations/versions/.
- Never rewrite an already-applied migration. Add a forward migration.
- Preserve immutable/append-only requirements for audit, market revisions, feature snapshots, forecasts, decisions and news assessments where specified.
- Define unique constraints and indexes from actual query patterns; verify query plans for high-volume access.
- Keep broker/network calls outside DB transactions.
- Test migration from current head, upgrade to head, constraints/triggers, rollback/failure behavior and PostgreSQL integration.
- Back up before applying migrations to any non-disposable database.

### 4.2 Migration files at baseline

The Git tree contains:

1. 0001_m2_persistence.py
2. 0002_m3_bar_fields.py
3. 0003_broker_time_metadata.py
4. 0004_quant_feature_immutability.py
5. 0005_risk_approval_tokens.py
6. 0006_daily_risk_state.py
7. 0007_forecast_provenance.py
8. 0008_instrument_contract_history.py
9. 0009_market_data_audit_append_only.py
10. 0010_news_assessment_immutable.py

Read each migration and its down_revision before changing schema. Do not assume numeric prefixes prove a linear chain; verify Alembic history/head.

### 4.3 Required database verification

- Apply migrations to a fresh PostgreSQL instance.
- Upgrade an existing supported schema to head.
- Verify immutable triggers reject UPDATE/DELETE where required.
- Verify foreign keys, uniqueness, indexes and JSON/schema constraints.
- Test concurrent idempotent inserts and revision races.
- Test transaction rollback and independent audit-session behavior.
- Verify point-in-time queries exclude later-arriving records and revisions.
- Verify backup and restore on an isolated database before release.

See DATA_AND_DATABASE.md and tests/test_postgres_migrations.py.

---

## 5. Local AI and model behavior

### 5.1 Required runtime design

- Unsloth Desktop/Studio local OpenAI-compatible endpoint is the selected v1 runtime path.
- Keep provider-specific behavior inside app/adapters/llm/; agents depend on a provider protocol/factory, not a runtime SDK.
- CPU inference is the required baseline. GPU acceleration is optional and capability-detected/benchmarked.
- No cloud LLM fallback in the trading decision path.
- Deterministic calculations (indicators, position sizing, risk, order validation, accounting) remain Python logic, not LLM output.
- Record model/runtime identity, exact version/digest, quantization, prompt/schema version, latency and evaluation evidence where relevant.
- Malformed, oversized, unavailable or low-quality output is rejected/marked unavailable. Downstream policy abstains if required analysis is missing.

### 5.2 Model acceptance

An HTTP response does not constitute model acceptance. Benchmark on the actual target PC:
- CPU, RAM, GPU/VRAM and storage consumption.
- Median and tail latency under realistic concurrency.
- Structured-output validity and retry/abstention behavior.
- Persian and English news handling where relevant.
- Entity/instrument mapping and evidence-span correctness.
- Repeatability and version drift.
- Adversarial, irrelevant, ambiguous and malformed inputs.

Do not select a model size or claim performance until hardware inventory and measurements exist. Fine-tuning is not initial scope; consider only with a clean, licensed dataset and independent evaluation.

---

## 6. MT5, timestamps and history

### 6.1 MT5 read-only commissioning

Read MT5_READ_ONLY_BRIDGE.md, MT5_TIME_POLICY.md and WINDOWS_DEPLOYMENT.md. The operator manually installs/opens MT5 and logs in to the intended demo account. Never place the broker password in the repository or .env. Verify demo identity, broker server, actual broker symbols, contract metadata, supported timeframes and history limits.

### 6.2 Time policy

All internal event times must be timezone-aware UTC. Preserve source/broker time, receive time, publication time, ingestion time and availability time as separate concepts where applicable. Do not infer broker offset from the workstation clock. DST transitions, ambiguous/nonexistent local times, broker offsets and bar-close availability follow the documented policy.

A historical bar/news item is visible to an agent only when its availability timestamp is at or before that agent's as-of boundary.

### 6.3 History coverage

Target at least three years where the selected broker exposes it; otherwise ingest maximum usable history and report actual coverage and limitations. Do not silently fill missing history from another provider. Gap candidates may be normal weekends/session closures; use broker session information before classifying a gap as missing data.

---

## 7. Development environment and commands

### 7.1 Supported baseline

- Windows 11.
- Python 3.11–3.13 (pyproject.toml requires >=3.11,<3.14).
- PostgreSQL for integration/runtime persistence.
- Git and a virtual environment.
- MT5 package is Windows-only and installed through the optional mt5 dependency or documented operator setup.
- Local model runtime is separate from the Python package.

### 7.2 Fresh checkout

~~~powershell
git clone https://github.com/DeadBotKing/AI_Trading_System.git
cd AI_Trading_System
git switch main
git pull --ff-only origin main

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
~~~

Python 3.11, 3.12 and 3.13 are supported CI versions. Do not mix environments or install project dependencies globally.

### 7.3 Configuration

Copy .env.example to .env for local use only. Populate only values needed for the task. Validate names/defaults against app/core/settings.py; the template is not proof every setting is consumed by every entry point.

Configuration groups include app host/port/environment; dashboard username/password hash/session secret; PostgreSQL URL/pool limits; local LLM enabled/base URL/model/timeout/response limit; MT5 terminal path/demo identity/symbols/timeframes/history limit; loopback read API host/port/token; enabled instruments, logging and kill-switch defaults.

Never commit .env. Never put the broker password in application configuration.

### 7.4 Quality gates

Run from the activated environment:

~~~powershell
python -m pytest
ruff check .
ruff format --check .
mypy
~~~

For PostgreSQL migration/integration checks, use the disposable PostgreSQL service configured in .github/workflows/ci.yml. Never point destructive test setup at the operator's working database.

The CI workflow runs Windows Python 3.11/3.12/3.13 quality jobs and a PostgreSQL migration/integration job. Preserve parity between local checks and CI scopes.

### 7.5 Verified CI baseline

For commit dd2f529af24c9a85f2f012bf21c759b9cfdce190, GitHub Actions run 52129209438 completed successfully:
- Windows Python 3.11, 3.12 and 3.13 quality jobs: all steps passed.
- Unit tests, dashboard JavaScript syntax, Ruff lint, Ruff formatting and strict mypy passed on all three Windows jobs.
- PostgreSQL migrations/integration passed, including schema/append-only guard verification.

This is a repository CI baseline only. It does not prove real MT5 connectivity, Unsloth model quality, installer behavior, target-machine backup/restore or full end-to-end demo execution.

---

## 8. Required workflow for every code change

1. **Identify chapter/subchapter and acceptance item.** State exactly which requirement is being implemented.
2. **Refresh repository state.** Confirm current main head and working tree; do not work from a stale local copy.
3. **Inspect before editing.** Read relevant source, tests, schema/migrations and focused docs. Search call sites and consumers.
4. **Plan.** List files, contracts affected, compatibility implications, failure cases and tests.
5. **Implement complete behavior.** Include validation, failure handling, logging, idempotency, provenance and resource bounds as applicable.
6. **Test in layers.** Unit → boundary/negative → persistence/integration → regression → full CI.
7. **Review the diff.** Check security, secrets, typing, formatting, migrations, public API changes and unrelated edits.
8. **Update documentation.** Update this manual or focused documents and checklist in the same logical change. Never leave instructions contradicting code.
9. **Commit to main.** Use a precise commit message; do not create a development branch.
10. **Wait for CI.** Inspect every job and conclusion, not just workflow summary.
11. **Record evidence.** Add commit, CI run, test counts, operator evidence and limitations to the checklist.
12. **Report honestly.** Separate code complete, CI verified, target-machine verified and operator-approved.

For database or execution changes, add a migration/test and safety review before considering the task complete.

---

## 9. Definition of done

A component/task is VERIFIED COMPLETE only when applicable criteria are met:

- Requirements and behavior are unambiguous and consistent with approved scope.
- Source implements behavior; no placeholder or misleading stub is presented as complete.
- Typed inputs/outputs and schema compatibility are documented.
- Failure, stale, malformed, missing, duplicate and boundary cases are handled.
- Security and least-privilege boundaries are enforced.
- Data provenance, time semantics, auditability and idempotency are correct.
- Database changes have forward migrations and PostgreSQL integration evidence.
- Unit, negative, regression and relevant integration tests pass.
- Ruff lint/format and strict mypy pass.
- CI is green on supported Python versions and database jobs.
- Target-machine acceptance is complete where required.
- Operator gates and external permissions are recorded.
- Documentation, checklist and known limitations are updated.
- No unresolved critical/high severity defect remains.

Use distinct statuses:
- **Implemented:** code exists.
- **Tested:** named tests pass.
- **CI verified:** required CI jobs pass at the named commit.
- **Target verified:** validated on actual Windows/MT5/local-model environment.
- **Operator approved:** explicit human gate recorded.
- **Released:** release package and recovery procedure accepted.

Do not collapse these into one generic “done”.

---

## 10. Baseline audit findings and handoff blockers

Visible during the 2026-12-27 repository inspection. Reconcile before claiming handoff readiness.

1. **Checklist freshness:** its header says last reconciled at commit 62a7882, while inspected baseline is dd2f529. Refresh against current source and CI.
2. **Checklist semantics:** many tasks remain unchecked while source modules/tests for Agents 05–10 and the Supervisor already exist. Audit evidence; do not automatically mark complete or absent.
3. **README status:** README describes M0–M3 and says M4 is in progress, while the repository contains implementation/tests for Agents 05–10, dashboard, supervisor and execution/risk modules. README is not a complete implementation inventory; reconcile it against code and checklist.
4. **Implementation Plan drift:** its header and early sections describe an earlier implementation snapshot and explicitly label historical notes. Update the current-state summary without deleting history.
5. **Local AI documentation conflict:** LOCAL_AI_INFRASTRUCTURE.md selects Unsloth Desktop/Studio and says Ollama is not required; parts of WINDOWS_DEPLOYMENT.md still refer to Ollama. Resolve in favor of the currently approved local AI decision.
6. **Execution gate:** Agent 07 source/tests exist, but checklist says execution must remain disabled until M8/operator approval. Existing code is not authorization.
7. **Agent 03 source approval:** collector code and CI tests exist, but operator approval of source allowlist and current provider terms/rate limits remains blocked.
8. **Agent 04 runtime/semantic acceptance:** schema/provider tests exist, but target Unsloth quality/latency/health, canonical symbol mapping and calibration acceptance remain open.
9. **Real environment:** MT5 terminal behavior, actual broker history coverage, local model benchmarks, Windows installer/update, backup/restore and end-to-end demo workflow require target-machine evidence.
10. **Deployment scripts:** desired scripts in deployment documentation must be checked against actual tree before being promised; the baseline does not contain every proposed installer/start/stop/doctor script.

These are audit findings, not permission to change product scope. Resolve each through a documented decision and evidence.

---

## 11. Maintained developer handoff package

The following handoff documents now exist in `docs/` and are linked from README.md. They are source-derived baseline references and must be updated with material code/interface changes.

| Artifact | Purpose | Important limitation |
|---|---|---|
| [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md) | First-day entry point and mandatory reading order | Does not replace source review or task acceptance |
| [DEVELOPER_BUILD_MANUAL.md](DEVELOPER_BUILD_MANUAL.md) | Product scope, architecture map, safety, agent responsibilities and development workflow | Some sections intentionally point to focused specs |
| [AGENT_IMPLEMENTATION_REFERENCE.md](AGENT_IMPLEMENTATION_REFERENCE.md) | Observed public agent entry points, signatures and test map | Snapshot reference; inspect exact source and call sites before changes |
| [API_AND_EVENT_CONTRACTS.md](API_AND_EVENT_CONTRACTS.md) | Current dashboard, Supervisor and AG-UI route inventory, authentication boundary | OpenAPI/source remain authoritative; event payload details may depend on installed protocol version |
| [DATABASE_SCHEMA_REFERENCE.md](DATABASE_SCHEMA_REFERENCE.md) | ORM table inventory, persistence invariants and migration workflow | Navigational reference, not a generated ERD or exhaustive column/index catalogue |
| [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) | Verified clean setup, existing scripts, MT5 read-only workflow and diagnostics | Explicitly identifies installer/updater/backup automation that is not implemented |
| [TEST_AND_ACCEPTANCE_MATRIX.md](TEST_AND_ACCEPTANCE_MATRIX.md) | Requirement-to-source/test/CI/target evidence mapping | Matrix is not a substitute for reading assertions or target-machine evidence |
| [KNOWN_ISSUES_AND_DECISIONS.md](KNOWN_ISSUES_AND_DECISIONS.md) | Binding decisions, known blockers and first tasks | Must be reconciled as blockers close or decisions change |
| [PROJECT_COMPLETION_CHECKLIST.md](PROJECT_COMPLETION_CHECKLIST.md) | Detailed task status and evidence ledger | Current unchecked items still need reconciliation; do not infer a project percentage |

**Handoff interpretation:** a new developer has enough documentation to clone, understand the architecture and safety boundaries, locate the implementation/tests, run the existing workflows, and select a scoped open task. The package does not mean the complete trading product, target Windows deployment, installer/updater, local model quality, backup/restore or demo execution has been accepted.

Do not create empty documents or invent missing implementation details. When an exact column, method, event payload or behavior is needed, inspect current source, migration and tests; update the relevant reference in the same logical change.

---

## 12. Handoff acceptance test for a new developer

The project is ready for an independent developer only when that developer can, without oral explanation:

1. Clone main, install the supported Python environment and run documented tests/quality commands.
2. Start disposable PostgreSQL, apply migrations and pass database integration tests.
3. Explain the ten-agent dependency graph and Supervisor's restricted authority.
4. Locate implementation, contract, persistence and tests for every agent.
5. Explain point-in-time market/news selection and prevention of future leakage.
6. Explain demo-only boundary, Agent 08 approval and Agent 07 execution gate.
7. Run read-only MT5 diagnostics without exposing credentials.
8. Run a documented local-model health/quality check or identify the exact target-runtime blocker.
9. Identify features that are implemented, partial, unverified, blocked or excluded from v1.
10. Select an open checklist item, implement it without inventing requirements, add tests/docs, pass CI and provide traceable evidence.

If any step requires undocumented tribal knowledge, the handoff package is not complete.

---

## 13. Mandatory handoff references

- [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md) — entry point for a new programmer.
- [AGENT_IMPLEMENTATION_REFERENCE.md](AGENT_IMPLEMENTATION_REFERENCE.md) — source-derived public entry points and tests.
- [API_AND_EVENT_CONTRACTS.md](API_AND_EVENT_CONTRACTS.md) — routes, authentication and event boundary.
- [DATABASE_SCHEMA_REFERENCE.md](DATABASE_SCHEMA_REFERENCE.md) — ORM table inventory and migration workflow.
- [OPERATIONS_RUNBOOK.md](OPERATIONS_RUNBOOK.md) — verified install/run/diagnostic commands and limitations.
- [TEST_AND_ACCEPTANCE_MATRIX.md](TEST_AND_ACCEPTANCE_MATRIX.md) — requirement-to-evidence map.
- [KNOWN_ISSUES_AND_DECISIONS.md](KNOWN_ISSUES_AND_DECISIONS.md) — open blockers and binding decisions.

## 14. Related specifications

- README.md
- MASTER_SPECIFICATION.md
- SYSTEM_ARCHITECTURE.md
- AGENTS_SPECIFICATION.md
- DATA_AND_DATABASE.md
- LOCAL_AI_INFRASTRUCTURE.md
- TRADING_AND_RISK.md
- BACKTESTING_PROTOCOL.md
- AGENT_05_06_PIPELINE.md
- MASTER_SUPERVISOR_AND_ASSISTED_MODE.md
- MT5_READ_ONLY_BRIDGE.md
- MT5_TIME_POLICY.md
- WEB_DASHBOARD.md
- WINDOWS_DEPLOYMENT.md
- ROADMAP_AND_ACCEPTANCE.md
- PROJECT_COMPLETION_CHECKLIST.md
- IMPLEMENTATION_PLAN.md
