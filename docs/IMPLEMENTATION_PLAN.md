# AI Trading System — Technical Review & Engineering Implementation Plan

**Document:** `docs/IMPLEMENTATION_PLAN.md`
**Status:** DRAFT **v2.1 — M0 VERIFIED; M1/M2 IMPLEMENTED; M3 HISTORY INGESTION AND READ-ONLY API IMPLEMENTED; CI + TARGET-WINDOWS VALIDATION IN PROGRESS**
**Author role:** Principal Software Architect / Lead Engineer
**Original review date:** 2026-12-17 · **Revision date:** 2026-12-21
**Revision scope:** records M0 implementation progress and verification evidence alongside approved D1–D9 and Master Supervisor requirements. M0 repository scaffolding and CI are verified. M1 adds domain contracts, deterministic FSM and fail-closed demo safety primitives. M2 adds PostgreSQL persistence, migrations, repositories/UoW, durable jobs, immutable snapshots, point-in-time market/news queries and data-quality checks. Its Windows unit tests and PostgreSQL migration job now pass; Ruff and mypy quality gates remain pending. M3 adds a mock-tested, read-only MT5 adapter, broker metadata/bar persistence helpers, and a token-authenticated loopback GET API; target-terminal validation remains pending.

> **Historical-context note:** Part A and the original review notes below describe the repository snapshot inspected on 2026-12-17. They are historical findings, not the current repository state. Current delivery and validation status is recorded in §B.29.\n\n> **Rules observed while producing this document:**
> - No existing specification file has been modified. This is the only file changed, as required by `docs/ARENA_BUILD_INSTRUCTIONS.md` §1.3.
> - M0 foundation code and tests have now been added on the implementation branch. No trading behavior, broker connection, agent behavior or execution capability is implemented or claimed.
> - All 10 agents are retained at full scope. The architecture is not simplified into a single trading bot.
> - Nothing in this document claims a test result, broker connection, backtest outcome, or integration that has not actually been executed. Compatibility statements are marked as *documented expectations* to be verified on the target Windows 11 machine.
> - MT5, Windows services, and GPU inference **cannot** be exercised from this build environment. All such items are scheduled as operator-run target-machine validations.
> - The repository remains **PUBLIC** (operator decision). This document does not recommend otherwise.

---

## 0. Fresh-fetch verification record (revision v1.1)

This revision was produced from a **fresh clone of the repository from GitHub**, not from the previous workspace or memory.

| Item | Verified value |
|---|---|
| Remote | `https://github.com/DeadBotKing/AI_Trading_System.git` |
| Branch | `main` (only branch; no tags) |
| HEAD at fetch | `f305939aef35b6712cdcd76d5dc1ee876489c184` — `docs: add technical review and engineering implementation plan (DRAFT, awaiting operator approval)` |
| Total commits in history | **15** (14 pre-existing specification commits + 1 plan commit) |
| Working tree | clean (`git status --porcelain` empty) |
| File structure | 15 files: `README.md`, `.env.example`, `.gitignore`, 11 documents in `docs/`, plus this plan |
| Content identity check | `diff -r` between the fresh fetch and the copies read in full during v1.0: **zero differences**; SHA-256 recorded for every document (e.g. `MASTER_SPECIFICATION.md` = `c82f1791…`, `AGENTS_SPECIFICATION.md` = `bd4a2b50…`, `README.md` = `b6539c2d…`) |
| Conclusion | All 11 specification documents are **byte-identical** to the versions reviewed in v1.0. Findings F1–F12, G1–G11 and K1–K8 remain reconciled with the current specifications. Only repository-state claims and the visibility recommendation required correction (§A.1.1). |

### 0.1 Corrections to v1.0 (self-audit of the previous review)

| ID | v1.0 statement | Problem | Correction in v1.1 |
|---|---|---|---|
| **C1** | "Repository had a single commit (`fd5d61c`)" / "Commits: 1" | **Inaccurate.** The v1.0 clone used `git clone --depth 1`, which truncates history to the tip commit. The repository actually contains **15 commits**; `fd5d61c` was simply the tip at first inspection. | §A.1 now records the full 15-commit history, dates, and messages, verified from a full (non-shallow) clone. Root cause of the error documented. |
| **C2** | "docs/, ~940 lines total" | **Minor inaccuracy.** The 11 specification documents total **874 lines** (the ~940 figure mixed in README/`.env.example`/`.gitignore`). | §A.1 corrected to 874 lines across the 11 spec documents. |
| **C3** | Security controls included: "Repository kept private before any operational configuration lands (README warning)" | **Conflicts with the operator's standing decision:** the repository must remain **PUBLIC**; recommending privacy as a project requirement is no longer allowed. | Removed. §B.7 now states the PUBLIC-visibility decision and compensating controls. The README's original privacy sentence is left unmodified (spec freeze) and the divergence is recorded as finding **F13** — without recommending any visibility change. |
| **C4** | Header described repo state as "documentation baseline only (single commit …)" | Stale after the plan itself was committed, and wrong per C1. | Header and §A.1 rewritten against the fresh fetch; verification record added in §0. |

No other inconsistencies introduced by the v1.0 review were found: the agent understanding (§A.2), architecture diagrams (§A.3), stack evaluation (§A.5), hardware analysis (§A.6), milestone sequence (§B.4), and all technical findings were re-checked against the byte-identical specifications and stand as written.

---

# PART A — TECHNICAL REVIEW

## A.1 Repository inspection (fresh fetch — corrected)

| Item | Finding |
|---|---|
| Commit history | **15 commits** (see table below) — not one. Root cause of the v1.0 error: shallow clone (`--depth 1`); corrected per C1. |
| Branches / tags | `main` only (matches `origin/HEAD`); no tags |
| Root files | `README.md`, `.env.example`, `.gitignore` |
| `docs/` | **11 specification documents, 874 lines total** (corrected per C2), plus `IMPLEMENTATION_PLAN.md` (this document) |
| Code | **None.** No `app/`, `tests/`, `migrations/`, `pyproject.toml`, CI, or scripts |
| Secrets | None found; `.env.example` contains only placeholders |
| Status declared by README | "Documentation baseline only. Implementation has not yet been generated or validated." (still accurate — verified against fresh README) |

### A.1.1 Full commit history (verified)

| # | SHA (short) | Date | Message |
|---|---|---|---|
| 1 | `61b7faf` | 2026-12-17 21:09:29 +0330 | docs: add project overview and navigation |
| 2 | `e660687` | 2026-12-17 21:09:31 +0330 | docs: define master product and technical specification |
| 3 | `76fbac7` | 2026-12-17 21:09:33 +0330 | docs: document system architecture and component boundaries |
| 4 | `4911845` | 2026-12-17 21:09:36 +0330 | docs: specify responsibilities and contracts for all ten agents |
| 5 | `e207003` | 2026-12-17 21:09:38 +0330 | docs: define data model and point-in-time data rules |
| 6 | `2708620` | 2026-12-17 21:09:41 +0330 | docs: specify local model and AI infrastructure |
| 7 | `ea1105b` | 2026-12-17 21:09:43 +0330 | docs: define demo execution and risk safety controls |
| 8 | `6d0f336` | 2026-12-17 21:09:45 +0330 | docs: specify leakage-free walk-forward evaluation |
| 9 | `fa18d20` | 2026-12-17 21:09:47 +0330 | docs: define local web dashboard requirements |
| 10 | `42c879a` | 2026-12-17 21:09:49 +0330 | docs: define Windows 11 installation and operations |
| 11 | `0e8d802` | 2026-12-17 21:09:51 +0330 | docs: add staged implementation prompt for Arena agent |
| 12 | `42dbdf4` | 2026-12-17 21:09:54 +0330 | docs: add roadmap and measurable acceptance criteria |
| 13 | `5adc7b1` | 2026-12-17 21:09:56 +0330 | chore: ignore local secrets, runtime data and generated artifacts |
| 14 | `fd5d61c` | 2026-12-17 21:09:58 +0330 | chore: add safe local configuration template |
| 15 | `f305939` | 2026-12-17 18:08:38 +0000 | docs: add technical review and engineering implementation plan (DRAFT, awaiting operator approval) ← **current HEAD** |

Commits 1–14 were pushed as a batch and constitute the specification baseline. Commit 15 is this plan. No implementation commits exist.

**Overall assessment of the specifications:** an unusually disciplined specification set. The safety model (demo-only enforcement, Agent-7-only order submission, single-use payload-bound approval tokens, fail-closed defaults, point-in-time data access, untouched holdout), the agent contract (versioned Pydantic envelopes), and the milestone gates in `ARENA_BUILD_INSTRUCTIONS.md` are coherent and implementable. Findings below are mostly *gaps and decisions to be closed*, not contradictions of intent.

## A.2 My understanding of the complete project

### A.2.1 Objective

A local-first, single-workstation (Windows 11) platform that runs **10 logical agents** as a supervised pipeline: collect market + news data → compute quantitative features and regime → classify news → forecast with calibrated uncertainty → propose or abstain (BUY/SELL/HOLD/NO_TRADE) → independent deterministic risk approval with sizing → sole-executor order submission to an **MT5 demo account** → independent leakage-free evaluation → research loop that proposes versioned candidates but can never silently change anything live. Profitability is explicitly *not* the claim; the product is engineering research plus controlled demo validation, with full auditability of every input, model, decision, and order.

### A.2.2 The 10 agents and their responsibilities

| # | Agent | Role | Critical constraint |
|---|---|---|---|
| 1 | Market Data Collector | Connect to MT5, discover real symbol/contract metadata, ingest ticks/bars/quotes/sessions, normalize timestamps, flag gaps/duplicates/staleness | No signals, no orders |
| 2 | Quantitative Market Analyst | Deterministic indicators (SMA/EMA/ADX/RSI/MACD/ATR/BB/volatility/S-R), regime classification, feature versioning, warm-up/NaN/timeframe policy | No future bars; indicator output ≠ probability |
| 3 | Global News Collector | Allowlisted sources, rate limits, dedup, **publication vs ingestion timestamps**, corrections, late-arrival tracking | No invented text, no paywall bypass |
| 4 | News Intelligence Analyst | Local-LLM semantic extraction: entities, category, sentiment/direction, impact, horizon, reliability, evidence spans | Factual extraction separated from inference; sentiment alone ≠ order |
| 5 | Price Forecasting Engine | Naive/statistical baselines + LightGBM first; quantiles/intervals, calibration, training cutoff; heavier models only after measured OOS gain | No training on final holdout |
| 6 | Trading Decision Engine | Emits proposal or first-class NO_TRADE with entry/SL/TP/expiry/thesis/invalidation/evidence/strategy version | Cannot size risk, bypass Agent 8, or submit |
| 7 | Execution Engine | **Only** component allowed to submit orders. Demo identity check, symbol mapping, fresh quote/spread guard, `order_check`, volume/stops/filling validation, idempotency, submit, reconcile | Rejects non-demo; never blind-retries a timeout |
| 8 | Portfolio & Risk Manager | Independent deterministic pre-trade gate: risk-to-stop sizing (contract size, tick value, FX conversion), exposure/concentration/daily-loss/drawdown/position-count limits; issues **single-use approval token bound to exact payload hash** | LLM never sizes or authorizes; missing metadata ⇒ reject |
| 9 | Research & Continuous Learning | Hypotheses, reproducible experiments, closed-trade root-cause analysis (winners too), versioned knowledge base (INVESTIGATING→CANDIDATE→VALIDATED/REJECTED/DEPRECATED) | Cannot touch active strategies/models/limits; promotion needs tests + human approval |
| 10 | Testing & Evaluation Agent | Sequential point-in-time walk-forward with **frozen predictions before outcome reveal**, cost-aware broker simulation, per-agent + whole-pipeline metrics, untouched final holdout | Cannot inspect/tune on holdout; sends evidence to Agent 9 |

### A.2.3 Control flow of one decision cycle (as specified)

```
Agent 1 (market data) ──┐
                        ├─> Agent 2 (features/regime) ──> Agent 5 (forecast) ──> Agent 6 (proposal|NO_TRADE)
Agent 3 (news) ────────┘         ▲                              │
        │                        │                              ▼
        └─> Agent 4 (news intel) ┘                     Agent 8 (risk: APPROVE+token | REJECT)
                                                             │ token bound to payload hash
                                                             ▼
                                              Agent 7 (validate → submit to MT5 DEMO)
                                                             │
        ┌────────────────────────────────────────────────────┘
        ▼
Agent 10 (freeze, score, evaluate all agents, preserve holdout) ──evidence──> Agent 9 (research → candidates → back to Agent 10; human approves promotion)
```

Persistence of state-machine transitions (`IDLE → DATA_CHECK → ANALYSIS → FORECAST → DECISION → RISK_CHECK → EXECUTION_CHECK → SUBMITTED/REJECTED → RECONCILIATION → COMPLETE`, plus `ABORTED_NO_TRADE` and `HALTED`) is mandatory so a restart can never repeat an order.

### A.2.4 Non-negotiable principles (extracted)

Fail closed; no leakage/look-ahead; no order without risk approval + protective SL; Agent 7 sole submitter; Agent 9 cannot mutate active state; Agent 10 owns an untouched holdout; everything versioned and auditable; no feature represented as complete that isn't; no cloud LLM in the decision path; live trading structurally impossible in v1.

## A.3 Architecture diagram (as specified — to be implemented)

### A.3.1 Deployment topology (single Windows 11 workstation)

```
┌────────────────────────────── Windows 11 workstation (i7, 32 GB RAM, GPU TBD) ──────────────────────────────┐
│                                                                                                             │
│  ┌────────────────┐   ┌──────────────────────────────────────────────────────────────────────────────────┐   │
│  │ MetaTrader 5   │   │  Python application runtime (Windows-native venv, pinned deps)                   │   │
│  │ terminal       │   │  ┌────────────┐  ┌───────────────────────────────────────────────────────────┐   │   │
│  │ (DEMO account) │◄──┼─►│ MT5 ADAPTER│  │ FastAPI backend  (bind 127.0.0.1:8000, local auth)        │   │   │
│  │                │   │  │ (only place│  │  ├─ REST API + WebSocket/SSE (OpenAPI contracts)          │   │   │
│  └────────────────┘   │  │  importing │  │  ├─ Health / readiness / kill-switch / emergency stop      │   │   │
│           ▲           │  │  MetaTrader│  │  └─ Job management, audit commands                        │   │   │
│           │ quotes/   │  │  5 package)│  └───────────────────────────────────────────────────────────┘   │   │
│           │ orders    │  └─────┬──────┘                                                                  │   │
│           │           │        │             ┌─────────────────────────────────────────────────────┐     │   │
│  ┌────────┴─────────┐│        │             │ ORCHESTRATOR (explicit state machine + checkpoints)  │     │   │
│  │ Browser (local)  ││        │             │  cycle scheduling · timeouts · retries · idempotency │     │   │
│  │ 127.0.0.1:8000   ││        │             └───────────────────────┬─────────────────────────────┘     │   │
│  │ React+TS dashboard│◄───────┼── API only (never touches DB/MT5/LLM directly)                          │   │
│  └──────────────────┘│        │             ┌───────────────────────▼─────────────────────────────┐     │   │
│                      │        │             │ AGENT LAYER (10 modules, typed contracts, no shared │     │   │
│                      │        │             │  mutable state)                                    │     │   │
│                      │        │             │  A1 market · A2 quant · A3 news · A4 news-intel     │     │   │
│                      │        │             │  A5 forecast · A6 decision · A7 execution (sole)    │     │   │
│                      │        │             │  A8 risk (deterministic gate) · A9 research · A10   │     │   │
│                      │        │             └───┬───────────────┬───────────────────┬───────────┘     │   │
│                      │        │                 │               │                   │                 │   │
│                      │        │   ┌─────────────▼──┐  ┌─────────▼────────┐  ┌───────▼──────────┐      │   │
│                      │        │   │ DOMAIN SERVICES │  │ ADAPTERS         │  │ ARTIFACT STORE   │      │   │
│                      │        │   │ risk engine     │  │ llm: Ollama      │  │ (models, prompts,│      │   │
│                      │        │   │ order validator │  │ news: allowlist  │  │  reports,        │      │   │
│                      │        │   │ point-in-time   │  │ cache: Redis?    │  │  snapshots)      │      │   │
│                      │        │   │ data service    │  │ mt5: only A7 may │  └──────────────────┘      │   │
│                      │        │   │ feature pipeline│  │  submit orders   │                            │   │
│                      │        │   │ model registry  │  └─────────────────┘                            │   │
│                      │        │   │ backtest engine │                                                │   │
│                      │        │   │ reporting       │                                                │   │
│                      │        │   └───────┬─────────┘                                                │   │
│                      │        │           │                                                          │   │
│  ┌───────────────────▼────────▼───────────▼──────────────────────┐   ┌─────────────────────────────┐  │   │
│  │ PostgreSQL (+ TimescaleDB where supported)                    │   │ Ollama (local model runtime)│  │   │
│  │  10 domains: market · news · analytics · forecasts · decisions│   │  provider abstraction above │  │   │
│  │  · risk · trading · research · evaluation · operations        │   │  it; JSON→Pydantic validated│  │   │
│  │  + append-only audit_events + state-machine checkpoints       │   │  no cloud fallback          │  │   │
│  └───────────────────────────────────────────────────────────────┘   └─────────────────────────────┘  │
│  ┌────────────────────────────┐                                                                    │
│  │ Redis (optional; or        │   PowerShell: install.ps1 · doctor.ps1 · start.ps1 · stop.ps1 · test.ps1│
│  │ documented Windows        │   Secrets: env vars / Windows Credential Manager                       │
│  │ alternative)              │   Kill switch default = ON (fail closed)                                │
│  └────────────────────────────┘                                                                       │
└───────────────────────────────────────────────────────────────────────────────────────────────────────┘
        ▲                                    ▲
        │ permitted internet egress          │ (v1: NONE — inference, DB, risk, UI all local)
        └── approved market data & news sources only
```

### A.3.2 Control-flow / trust boundaries

```
                    UNTRUSTED INPUTS                     │        TRUSTED LOCAL CORE
  ┌──────────────────────────────────────┐               │  ┌────────────────────────────────────────────────┐
  │ MT5 quotes/bars/account  │ news feeds│               │  │  Orchestrator state machine (persisted)       │
  └────────────┬─────────────┴─────┬─────┘               │  │  IDLE→DATA_CHECK→…→RECONCILIATION→COMPLETE    │
               ▼                   ▼                     │  │  failure → ABORTED_NO_TRADE · kill → HALTED   │
        ┌────────────┐      ┌────────────┐                │  └───┬────────────────────────────────────────────┘
        │ Agent 1    │      │ Agent 3    │                │      ▼
        └─────┬──────┘      └─────┬──────┘                │  A2/A4/A5 (deterministic features, LLM only for
              ▼                   ▼                       │   semantic extraction — never sizing/approval)
        ┌────────────┐      ┌────────────┐                │      ▼
        │ Agent 2    │      │ Agent 4    │                │  A6 proposal (hash) → A8 deterministic risk gate
        └─────┬──────┘      └─────┬──────┘                │      │  single-use token ⇔ payload hash, account,
              └────────┬──────────┘                       │      │  volume, SL, TP, expiry
                       ▼                                  │      ▼
                 ┌────────────┐                           │  A7 pre-submit 12-point gate (demo identity,
                 │ Agent 5    │                           │      freshness, session, margin, idempotency…)
                 └─────┬──────┘                           │      ▼
                       ▼                                  │  MT5 order_check → order_send → reconcile
                 ┌────────────┐                           │      ▼
                 │ Agent 6    │                           │  Audit log (append-only) → A10 → A9 (proposals only)
                 └────────────┘──HOLD/NO_TRADE────────────│  (NO_TRADE is the most common correct path)
                                                           │  HARD BOUNDARIES:
                                                           │   · only adapters/mt5 imports `MetaTrader5`
                                                           │   · only A7's execution service submits orders
                                                           │   · dashboard: read via API, mutations via commands
                                                           │   · A9: no write to active aliases
                                                           │   · A10: immutable runs; holdout sealed from A9
                                                           └────────────────────────────────────────────────┘
```

## A.4 Findings: inconsistencies, missing requirements, risks, unresolved decisions

Severity: **H** = must be resolved before the affected milestone · **M** = resolve during design, affects quality/effort · **L** = clarification/polish.
*Reconciliation status (v1.1): all findings below were re-checked against the fresh fetch; specifications are byte-identical to v1.0, so all findings stand unchanged.*

### A.4.1 Technical inconsistencies / ambiguities in the specifications

| ID | Sev | Finding | Location | Proposed resolution (requires approval) |
|---|---|---|---|---|
| F1 | M | `.env.example` ships `LIVE_TRADING_ENABLED=false`, but `TRADING_AND_RISK.md` §1 states *no environment override may enable live trading in v1*. A variable named as an enable-flag implies a code path where `true` enables live trading — which must not exist. | `.env.example`, `TRADING_AND_RISK.md` | Keep the variable purely as a **tripwire**: if it is ever `true`, startup aborts with a fatal error. Alternatively delete it. (See R5.) |
| F2 | L | The suggested repository layout has `app/dashboard/` but no location for the **React + TypeScript frontend** mandated by `WEB_DASHBOARD.md` §2. | `SYSTEM_ARCHITECTURE.md` §4 | Add a top-level `web/` directory; treat `app/dashboard/` as backend dashboard endpoints only. (See R12.) |
| F3 | H | **TimescaleDB "where supported"** on a native Windows 11 host is doubtful: recent TimescaleDB versions do not publish native Windows installers (documented expectation — *must be verified*). The spec gives no fallback. | `MASTER_SPECIFICATION.md` §2, `DATA_AND_DATABASE.md` §2 | Decide explicitly: (a) plain PostgreSQL with declarative partitioning for v1 [recommended], (b) TimescaleDB via WSL2/Docker, or (c) verify a Windows package exists. (See R2.) |
| F4 | M | **Redis** is "optional but recommended" with "a documented Windows-compatible deployment," yet official Redis has no modern native Windows build (documented expectation — *must be verified*), and the spec does not state what breaks when Redis is absent. | `MASTER_SPECIFICATION.md` §2, `SYSTEM_ARCHITECTURE.md` §1 | Define the no-Redis path (durable job/queue table in PostgreSQL + in-process scheduler) so "optional" is operationally real; document Memurai or WSL2/Docker as the Redis options. (See R3.) |
| F5 | M | Orchestration is **"LangGraph or a comparably testable state-machine workflow"** — an unresolved choice that shapes checkpointing, retries, and test strategy. | `MASTER_SPECIFICATION.md` §2, `SYSTEM_ARCHITECTURE.md` §5 | Decision required before M1 (see D1, R4). |
| F6 | M | Python is "3.11 or a currently supported compatible version **after validating MetaTrader5**" — the `MetaTrader5` PyPI package is Windows-only and publishes wheels per CPython minor version; the exact matrix must be checked against the installed package version **on the target machine**. Cannot be validated from this environment. | `SYSTEM_ARCHITECTURE.md` §7 | Pin Python in M0 provisionally at 3.11.x; hard gate at M3 target validation. (See R1.) |
| F7 | L | `confidence` must have "a documented meaning, or null," but no central registry of per-agent confidence semantics exists. | `MASTER_SPECIFICATION.md` §5 | Add a confidence-semantics table to the contracts documentation (meaning, range, calibration status per agent). |
| F8 | M | The **daily loss cap / drawdown window boundary** (UTC vs broker server time vs local time) is undefined; matters for BTCUSD (24/7) vs FX sessions and Friday rollover. | `TRADING_AND_RISK.md` §3 | Define explicitly; recommend broker-server-time day boundaries taken from `account_info`, recorded in config, converted to UTC for audit. (See R11.) |
| F9 | M | **Concurrency/atomicity mechanism** for Agent 8's portfolio-level limits ("enforce all limits atomically") is unspecified — multiple instrument cycles may run concurrently and race on total-open-risk/daily-loss/position-count. | `TRADING_AND_RISK.md` §3 | Design decision: serialize all risk decisions through a single in-process risk actor (recommended) backed by DB row locks / serializable transactions as a second line. (See R9.) |
| F10 | L | Dashboard "local authentication/session protection" has no concrete mechanism. | `WEB_DASHBOARD.md` §5 | Decide: first-run generated bearer token printed by `start.ps1` + HttpOnly session cookie [recommended], or OS-integrated. (See D6/R13.) |
| F11 | L | `WINDOWS_DEPLOYMENT.md` never mentions **Windows sleep/hibernate** — a sleeping host silently pauses cycles, staleness checks, and reconciliation. | `WINDOWS_DEPLOYMENT.md` | Doctor must detect power plan and warn; `start.ps1` may (with consent) prevent sleep while the system runs. (See R17.) |
| F12 | L | "Alert the operator" (e.g., if SL cannot be confirmed) has no channel specified. | `TRADING_AND_RISK.md` §6 | v1: dashboard banner + structured log + Windows notification; defer email/Telegram. (See R15.) |
| F13 | L | **Visibility guidance divergence:** `README.md` states "Keep this repository private before adding sensitive implementation details or operational configuration," while the operator's standing decision is that the repository **must remain PUBLIC**. | `README.md` (unmodified per rules) | Operator decision governs: **PUBLIC is fixed**; this plan does not recommend privacy. The README sentence is left untouched (spec freeze) and recorded here as a known divergence. Compensating controls: §B.7 (strict secret hygiene so public visibility is safe). |

### A.4.2 Missing requirements (not covered anywhere in the specs)

| ID | Sev | Gap |
|---|---|---|
| G1 | **H** | **Historical news availability for backtesting.** Agent 3 only collects news *going forward*. For any period before collection began there is no `ingested_at_utc` at all — and the spec (correctly) forbids backdating. The evaluation scope of Agent 4/6 over history is therefore undefined. Options: (a) v1 walk-forward news-aware evaluation starts at the first real collection date; (b) acquire a licensed news archive with release timestamps and label publication-only fidelity as reduced; (c) evaluate news-blind baseline vs news-aware from collection start onward. (See R6, D4.) |
| G2 | **H** | **Historical market data source & depth.** MT5 broker history is depth-limited (esp. M1/ticks; BTCUSD CFD history can be short). No decision on external historical import (CSV/vendor) with provenance, nor on required history span for walk-forward. (See R7, D4.) |
| G3 | M | **Scheduling/cadence** undefined: decision-cycle interval per instrument/timeframe, news polling interval, reconciliation interval, health-check cadence, backtest scheduling windows. (See R8.) |
| G4 | M | **Strategy artifact format**: what *is* a `strategy_version` for Agent 6 (declarative YAML config? Python code?) and how Agent 9's candidates are packaged/tested/promoted is unspecified, as is the "active alias" mechanism referenced in `SYSTEM_ARCHITECTURE.md` §3 but absent from `DATA_AND_DATABASE.md`. |
| G5 | M | **LLM reproducibility policy**: temperature/seed settings, whether raw prompts/responses (redacted) are persisted, and how residual nondeterminism is handled given "every decision versioned and auditable." (See R14.) |
| G6 | M | **Position mode**: MT5 accounts are hedging or netting; this changes order lifecycle, partial closes, and risk aggregation. Must be part of discovered account metadata. (See R10.) |
| G7 | L | **Staleness thresholds** ("fresh quote", "stale data") are undefined numerically — must be per-instrument/per-timeframe configuration with defaults. |
| G8 | L | **Retention defaults** for ticks/news/derived data are "configurable" but have no defaults. |
| G9 | L | **Performance acceptance targets** absent (walk-forward runtime, API latency, data-ingest throughput) — needed to make "acceptance" objective. (See R16.) |
| G10 | L | **CI strategy for Windows-only tests** (the `MetaTrader5` import, PowerShell scripts) vs cross-platform CI not specified. |
| G11 | L | **Alerting/notification** channel and escalation for emergency conditions (see F12). |

### A.4.3 Implementation risks (technical, not spec defects)

| ID | Sev | Risk | Mitigation |
|---|---|---|---|
| K1 | **H** | **Point-in-time walk-forward performance.** Naive day-by-day reveal over years of data with per-day frozen outputs is O(days) over growing tables; with Agent 4 (LLM) in the loop it multiplies. | Append-only versioned storage + `as_of` indexed queries; daily materialized snapshot boundaries; cache news assessments by `(content_hash, model_version)`; fold-parallel evaluation (folds are independent); benchmark gate in M6 before scale-up. |
| K2 | **H** | **MT5 integration quirks**: partial fills, async order states, rejections, terminal not running/logged out, symbol naming, filling modes (FOK/IOC/RETURN), stops level/freeze level, stop *verification* after fill, account position mode, server-time drift, `order_send` timeouts. | Thin adapter with exhaustive state mapping (`UNKNOWN` → reconcile-before-retry), mock adapter for all tests, target-machine test checklist at M3/M8, never assume timeout = not placed. |
| K3 | **H** | **Single-box resource contention**: Postgres + Ollama + MT5 + Python workers + backtest on one i7/32 GB. OOM or CPU starvation during a backtest could stall risk checks (which must fail closed, not degrade). | RAM budget (§A.6), one resident LLM model max, execution disabled automatically when the system is in heavy backtest mode or health checks fail, backtests scheduled off-peak, bounded worker pools. |
| K4 | M | **LLM structured-output reliability** (Agent 4): malformed JSON, hallucinated entities, drift across model updates. | JSON-schema/Pydantic validation with retry-then-abstain, mock LLM for tests, model version pinned in registry, regression suite over golden news items, no-LLM degraded mode. |
| K5 | M | **Windows operational fragility**: terminal session lock/logoff, sleep (F11), Defender/AV interfering with Python/Ollama, port conflicts, path/encoding issues, long-path limits. | `doctor.ps1` diagnostics, loopback-only ports with configurable values, documented firewall guidance, idempotent scripts, target-machine commissioning checklist. |
| K6 | M | **News provider terms/rate limits/keys** — an unresolved external dependency that can block M4. | Provider interface + allowlist; operator selects sources (D3); mock provider for tests; no scraping against terms. |
| K7 | M | **Decimal/rounding correctness** in money, price, and volume math across FX conversion, tick value, and lot steps. | `decimal.Decimal` end-to-end, explicit rounding policy per field (documented), property-based tests (risk never exceeds limit, volume always broker-compliant). |
| K8 | L | **Clock skew** between app, MT5 server, and news sources affects freshness and point-in-time correctness. | All timestamps UTC with recorded source; skew monitor in health checks; NTP guidance in operator manual. |

### A.4.4 Decision status (current as of 2026-12-18)

Operator decisions D1–D9 are recorded in §§B.14–B.21. The original options and recommendations in §B.11 are historical decision briefs, not open questions; where they conflict with the later decision record, the later approved record governs. D5 deliberately defers exact model/runtime selection until target-machine discovery and benchmarking. D1–D9 do **not** authorize implementation; explicit M0 authorization remains outstanding.

## A.5 Technology stack evaluation & Windows 11 compatibility

All "Windows status" entries are **documented expectations to be verified by `scripts/doctor.ps1` and M3/M10 target validation** — none have been validated in this environment.

| Layer | Proposed choice | Windows 11 status (expected) | Risk / notes | Verdict |
|---|---|---|---|---|
| Language | Python 3.11.x (pin exact) | ✅ First-class | Must match `MetaTrader5` wheel availability; verify matrix at M0/M3 | **Adopt**, pending F6/R1 |
| MT5 bridge | `MetaTrader5` PyPI package | ⚠️ **Windows-only**, requires installed + running + logged-in terminal; wheels per CPython minor version | Cannot run in CI/Linux; only `adapters/mt5/` may import it; mock adapter everywhere else | **Adopt** with hard seam (spec already mandates) |
| API | FastAPI + Uvicorn (loopback) | ✅ Pure Python | Bind 127.0.0.1 default; local auth for mutations | **Adopt** |
| Schemas | Pydantic v2 + `pydantic-settings` | ✅ | Versioned envelopes per spec | **Adopt** |
| ORM/migrations | SQLAlchemy 2.0 + Alembic + psycopg 3 | ✅ | `postgresql+psycopg://` matches `.env.example` | **Adopt** |
| RDBMS | PostgreSQL 16/17 native (EDB installer) | ✅ Native Windows installers exist | TimescaleDB Windows support doubtful (F3); partitioning fallback | **Adopt**, Timescale = conditional (R2) |
| Time-series | TimescaleDB *if* supported | ⚠️ Verify | If not: declarative partitioning + BRIN/B-tree indexes | **Conditional** |
| Cache/queue | Redis *where justified* | ⚠️ No official modern Windows build (F4) | Options: Memurai (protocol-compatible), WSL2/Docker, or **Postgres-backed durable queue** | **Adopt with no-Redis fallback** (R3) |
| LLM runtime | Ollama behind provider abstraction | ✅ Native Windows installer; CPU (llama.cpp) and NVIDIA CUDA/Vulkan | GPU unknown → hardware discovery first; CPU-only viable for ≤8B quantized models at low concurrency | **Adopt** |
| Orchestration | LangGraph **or** custom state machine | ✅ both cross-platform | Unresolved (F5/D1); affects checkpoint design | **Decision required** |
| Quant ML | scikit-learn, LightGBM (+ optional XGBoost) | ✅ Windows wheels | PyTorch deferred unless justified (spec) | **Adopt** |
| Numerics | numpy, pandas | ✅ | Chunked processing for large walk-forwards | **Adopt** |
| Frontend | React + TypeScript (Vite), `lightweight-charts` (candles) + `echarts` or Recharts (stats) | ✅ Node toolchain on Windows | Layout gap F2 (`web/`); OpenAPI-generated types | **Adopt** (R12) |
| Secrets | Environment variables + Windows Credential Manager (`keyring`) | ✅ | Never in source control (spec) | **Adopt** |
| Testing | pytest, pytest-asyncio, Hypothesis (risk math), import-linter (architecture boundaries) | ✅ | MT5 tests are mock-only in CI | **Adopt** |
| Quality | ruff (lint+format), mypy (strict on `app/`), pre-commit optional | ✅ | Per M0 | **Adopt** |
| Env manager | `uv` (or pip-tools fallback) with lockfile | ✅ | Pinned deps per spec; `pip-audit` in CI | **Adopt** |
| CI | GitHub Actions: Linux job (lint/type/unit/contract/integration + Postgres service) + optional Windows job (non-MT5) | ✅ | MT5 & PowerShell scripts validated only on target | **Adopt** (G10) |
| Containers | Docker Desktop/WSL2 *only if* operator chooses Timescale/Redis via containers | ⚠️ WSL2 virtualization required; **license** is free only for personal/small-business (≤250 employees *and* ≤$10M revenue) | Spec says don't assume Docker is installed | **Optional**, not default |
| Local auth/session | HttpOnly signed cookie + CSRF token; first-run generated admin token | ✅ | D6/R13 | **Decision** |

**Stack compatibility conclusion:** the proposed stack is viable on Windows 11 with **no architectural change required**. The three genuine friction points are (1) TimescaleDB, (2) Redis, (3) the Windows-only MT5 package — all solvable exactly as the specs anticipate (documented Windows-compatible deployment, mock adapters), provided decisions R2/R3 are approved early.

## A.6 Single-machine feasibility (i7, 32 GB RAM, GPU unknown)

**Verdict: FEASIBLE — with conditions.** The spec's own strategy (hardware discovery, model profiles, no hard-coded model size, no-LLM degraded mode, optional Redis, local-only services) is designed for exactly this constraint. The binding constraints are RAM during *concurrent* backtest + live cycle, and (if GPU is absent) LLM latency — both manageable by design choices below.

Indicative steady-state RAM budget (to be measured, not assumed — *no numbers below are measured results*):

| Consumer | Expected footprint | Notes |
|---|---|---|
| Windows 11 + desktop apps | 4–6 GB | OS baseline |
| MetaTrader 5 terminal | 0.5–1.5 GB | grows with chart count/history |
| PostgreSQL (tuned `shared_buffers` 2–4 GB) | 2–5 GB | incl. autovacuum/work_mem peaks |
| Redis/Memurai (if enabled) | 0.1–0.5 GB | optional |
| Python backend + orchestrator + workers | 1.5–3 GB | bounded worker pools |
| Backtest worker (pandas windows) | 2–6 GB peak | chunked; run when live cycle idle |
| Ollama resident model | 2.5–6 GB | 3B Q4 ≈ 2.5–3 GB; 7–8B Q4 ≈ 4.5–6 GB (documented sizing estimates) |
| **Headroom target** | ≥ 4 GB | fail-closed margin |

**Conditions for success:**
1. **Model profile ≤ 8B quantized (Q4-class), one model resident at a time** (`OLLAMA_MAX_LOADED_MODELS=1`), if no discrete GPU.
2. **Serialized heavy phases**: backtests run in a maintenance window or at reduced concurrency; health check automatically disables *new* entries if memory/health degrades (fail closed — never risk checks themselves).
3. **SSD required** (NVMe/SATA): DB, MT5 history, model files, artifacts. Recommend ≥ 50 GB free.
4. GPU decision tree (after `doctor` discovery):
   - **No GPU / iGPU only** → CPU llama.cpp: ≤3B for news extraction (latency-sensitive), ≤8B for research assistance; concurrency 1; LightGBM/sklearn unaffected (CPU-native).
   - **NVIDIA ≥ 6–8 GB VRAM** → 7–8B Q4 on GPU; comfortable.
   - **NVIDIA ≥ 12 GB** → 8–14B Q4 optional for Agent 9 research summarization.
   - Any case: **benchmark latency + structured-output reliability on the target PC before selecting a default** (spec already mandates this).
5. CPU: a modern i7 is sufficient for LightGBM on feature matrices of this scale and for the orchestration load; the only CPU-sensitive path is LLM decode, handled above.

---

# PART B — IMPLEMENTATION PLAN

## B.1 Proposed software stack (summary with justification)

Adopt the table in §A.5 as the baseline stack. Justifications for the consequential choices:

1. **Python 3.11.x, pinned** — mandated by specs; best-documented wheel matrix for the Windows-only `MetaTrader5` package; 3.11 keeps broad compatibility with scientific wheels (spec's own suggestion; verify at M0).
2. **FastAPI + Pydantic v2** — spec-mandated; gives us OpenAPI for the React frontend, dependency injection for auth/health, and the single place where the dashboard's "no direct DB writes" rule is enforced.
3. **PostgreSQL (native) with declarative partitioning; TimescaleDB conditional** — the point-in-time service needs transactional correctness + `as_of` queries with `available_at_utc` more than it needs hypertables; partitioning + BRIN indexes covers `market_ticks`/`market_bars` volumes for v1. Timescale remains an *optional acceleration* once a Windows deployment path is approved (R2).
4. **Redis optional with a Postgres-backed durable job/queue fallback** — keeps the spec's "operationally justified" test honest: the system must run correctly with Redis off (R3).
5. **Ollama behind a `ModelProvider` port** — spec-mandated; Ollama is the most operationally mature local runtime on Windows; the abstraction keeps the no-LLM degraded mode and future backends (llama.cpp server, vLLM-on-WSL) open.
6. **Custom persisted state machine with an orchestration port (default) vs LangGraph** — recommendation R4/D1: the specified cycle is a *linear, safety-critical* flow whose transitions must be auditable and whose every edge must be unit-testable. A ~300-line in-repo FSM persisted to Postgres satisfies "comparably testable state-machine workflow" with zero framework churn risk; an `OrchestratorPort` seam allows adopting LangGraph later without touching agents. LangGraph remains fully allowed by the spec and is the recommended choice *if* the team values its checkpoint/streaming/human-in-loop primitives over audit simplicity. **Operator decides (D1) — see §B.11.**
7. **React + TS (Vite) with OpenAPI-generated types** — spec-suggested; one chart library for candles (`lightweight-charts`) + one for panels (`echarts`) keeps the 11 screens maintainable; frontend never talks to DB/MT5/Ollama directly.
8. **`decimal.Decimal` everywhere money/price/volume touches** — spec-mandated; rounding policy documented per field.
9. **import-linter / AST architecture tests** — turn "only `adapters/mt5` may import `MetaTrader5`" and "only Agent 7 submits orders" from prose into CI-enforced contracts.

## B.2 Architecture patterns to be implemented

- **Hexagonal (ports & adapters)**: agents and domain services depend on interfaces (`MarketDataProvider`, `NewsProvider`, `ModelProvider`, `Clock`, `BrokerPort`, `CachePort`); MT5/Ollama/Redis are adapters; mocks implement the same ports for 100% CI coverage.
- **Contracts layer**: every inter-agent message is a versioned Pydantic model with the envelope fields required by `MASTER_SPECIFICATION.md` §5 (`schema_version`, `message_id`, `correlation_id`, `agent_id`, `created_at_utc`, `instrument`, `timeframe`, `data_as_of_utc`, `model_version`/`strategy_version`, `confidence`, `warnings`, `provenance`). Contract tests freeze these schemas.
- **Single writer per boundary**: only A7 writes orders; only A8 issues approval tokens; only A10 writes evaluation runs; only registry-alias service promotes versions (A9 writes candidates only).
- **Point-in-time service as the sole historical read path**: capability-scoped (fold + `as_of`), no raw DB credentials for agents under evaluation.
- **Fail-closed defaults**: `KILL_SWITCH_DEFAULT=true`, execution disabled after unexpected shutdown pending health check, missing/stale critical input ⇒ `NO_TRADE`/`ABORTED_NO_TRADE`.
- **Audit-first**: append-only `audit_events` with correlation IDs threading every cycle; structured JSON logs with secret redaction.
- **Agent 01 collection lifecycle**: persist start, staged, failed and caller transaction outcome events through an independent audit session; never equate staged data with committed data.

## B.3 Complete project directory structure

```
AI_Trading_System/
├── pyproject.toml                 # project metadata, pinned deps, tool config (ruff/mypy/pytest)
├── uv.lock                        # exact locked versions (or requirements.lock fallback)
├── README.md
├── .env.example                   # safe defaults only; LIVE_TRADING_ENABLED = tripwire (R5)
├── .gitignore
├── .github/workflows/ci.yml       # lint · type · unit · contract · integration (Postgres service)
├── app/
│   ├── main.py                    # FastAPI entrypoint (loopback bind, lifespan: health, reconciler)
│   ├── api/
│   │   ├── auth.py                # local session/token, CSRF, mutation authorization
│   │   ├── deps.py                # DI: uow, services, kill-switch state
│   │   ├── routes_system.py       # health, readiness, doctor summary, emergency stop
│   │   ├── routes_agents.py       # agent status, cycle control
│   │   ├── routes_market.py       # quotes, bars, features (read-only)
│   │   ├── routes_news.py         # articles + assessments
│   │   ├── routes_decisions.py    # forecasts, proposals, abstentions
│   │   ├── routes_risk.py         # exposure, limits, approvals/rejections
│   │   ├── routes_execution.py    # orders, fills, reconciliation (NO direct order placement)
│   │   ├── routes_backtest.py     # run config, progress, reports
│   │   ├── routes_research.py     # A9 knowledge base (read) + candidate submission (command)
│   │   ├── routes_audit.py        # searchable audit trail
│   │   └── ws_events.py           # SSE/WebSocket stream with reconnect/backoff
│   ├── core/
│   │   ├── config.py              # pydantic-settings, validation, config-version hashing
│   │   ├── logging.py             # structured JSON, correlation IDs, redaction
│   │   ├── errors.py              # explicit error taxonomy (typed, per spec)
│   │   ├── clock.py               # injectable UTC clock (skew-aware)
│   │   ├── money.py               # Decimal helpers, rounding policy per field
│   │   ├── ids.py                 # message/correlation/idempotency key generation
│   │   ├── kill_switch.py         # persisted kill switch + HALTED transitions
│   │   └── demo_guard.py          # demo-only enforcement (tripwire + account inspection)
│   ├── contracts/                 # versioned Pydantic inter-agent schemas
│   │   ├── envelope.py
│   │   ├── market.py  news.py  features.py  forecasts.py
│   │   ├── proposals.py  risk.py  orders.py  evaluation.py  research.py
│   │   └── confidence_registry.py  # documented meaning per agent (F7)
│   ├── orchestration/
│   │   ├── state_machine.py       # IDLE→…→COMPLETE | ABORTED_NO_TRADE | HALTED (persisted)
│   │   ├── cycle.py               # one decision cycle: wiring + timeouts + retries + cancellation
│   │   ├── scheduler.py           # cadence config (G3), queue, backoff
│   │   ├── checkpoint.py          # transition persistence (restart-safe, no duplicate orders)
│   │   └── ports.py               # OrchestratorPort (LangGraph-swappable seam, R4/D1)
│   ├── agents/
│   │   ├── base.py                # Agent protocol: typed I/O, health, version, latency metrics
│   │   ├── agent_01_market_data/
│   │   ├── agent_02_quant_analysis/
│   │   ├── agent_03_news_collector/
│   │   ├── agent_04_news_intelligence/
│   │   ├── agent_05_forecasting/
│   │   ├── agent_06_decision/
│   │   ├── agent_07_execution/    # SOLE order submission authority (import-linter enforced)
│   │   ├── agent_08_risk_portfolio/
│   │   ├── agent_09_research_learning/
│   │   └── agent_10_testing_evaluation/
│   ├── domain/                    # pure business logic: entities, value objects, enums, no I/O
│   ├── services/
│   │   ├── pit_data_service.py    # PointInTimeDataService (as_of, availability-time enforcement)
│   │   ├── risk_engine.py         # deterministic sizing & limits (Decimal; atomic, R9)
│   │   ├── approval_tokens.py     # single-use, payload-hash-bound tokens (HMAC + DB consume)
│   │   ├── order_validator.py     # 12-point pre-order gate (TRADING_AND_RISK §4)
│   │   ├── feature_pipeline.py    # A2 engine: warm-up, NaN policy, versioning
│   │   ├── model_registry.py      # immutable versions + active aliases (promotion path, G4)
│   │   ├── strategy_registry.py   # strategy_version artifacts + aliases (G4)
│   │   ├── reconciliation.py      # startup/periodic/uncertain-response reconciliation
│   │   ├── audit.py               # append-only audit writer
│   │   └── health.py              # component health aggregation, fail-closed decisions
│   ├── adapters/
│   │   ├── mt5/
│   │   │   ├── client.py          # ONLY module importing `MetaTrader5` (CI-enforced)
│   │   │   ├── account.py         # demo identification, position/trade mode, server time
│   │   │   ├── symbols.py         # discovery: contract specs, sessions, filling modes
│   │   │   ├── market_data.py     # ticks/bars/quotes with provenance + quality flags
│   │   │   ├── orders.py          # order_check/order_send/positions/deals (A7 only)
│   │   │   └── mock_mt5.py        # deterministic mock: fills, rejections, partials, timeouts
│   │   ├── news/                  # base + allowlisted providers + mock_news.py
│   │   ├── llm/                   # base ModelProvider + ollama_provider.py + mock_llm.py + cache
│   │   ├── cache/                 # redis_cache.py + in_process_cache.py (R3 fallback)
│   │   └── queue/                 # redis_queue.py + postgres_queue.py (R3 fallback)
│   ├── persistence/
│   │   ├── models.py              # SQLAlchemy ORM (10 domains + audit + checkpoints)
│   │   ├── repositories/          # one repo per domain; UoW with row locks (R9)
│   │   └── snapshots.py           # immutable dataset snapshot IDs (reproducibility)
│   ├── backtesting/
│   │   ├── runner.py              # walk-forward driver (M6 gate: leakage tests pass first)
│   │   ├── reveal.py              # sequential reveal: freeze → hash → reveal → score
│   │   ├── broker_sim.py          # cost-aware execution simulator (spread/comm/slippage/swap/margin)
│   │   ├── costs.py               # broker metadata vs labelled assumptions + sensitivity
│   │   ├── metrics.py             # forecast + trading metrics, segmentation
│   │   └── holdout.py             # sealed final holdout access control (A9 cannot read)
│   └── reporting/                 # equity curves, agent reports, exportable financial report
├── web/                           # React + TypeScript dashboard (Vite) — F2/R12
│   ├── src/screens/               # 11 screens per WEB_DASHBOARD.md §3
│   ├── src/api/                   # OpenAPI-generated types + client
│   └── src/components/charts/
├── migrations/                    # Alembic: full schema from DATA_AND_DATABASE.md §2
├── configs/
│   ├── instruments.yaml           # broker symbol map overrides, timeframes
│   ├── risk.yaml                  # A8 candidate limits (TRADING_AND_RISK §3)
│   ├── schedules.yaml             # cadences, staleness thresholds, poll intervals (G3/G7)
│   ├── models.yaml                # model profiles, context/concurrency budgets
│   ├── strategies/                # strategy_version artifacts (G4)
│   └── sources.yaml               # news source allowlist (D3)
├── prompts/                       # versioned prompt templates for A4/A9 (G5)
├── scripts/                       # install.ps1 doctor.ps1 start.ps1 stop.ps1 test.ps1 (spec §4)
├── tools/                         # hardware benchmark, data import w/ provenance, seed utilities
├── tests/
│   ├── unit/                      # every calculation & state transition
│   ├── contract/                  # agent schema compatibility (versioned envelopes)
│   ├── integration/               # DB repositories, MT5 mock adapter, API
│   ├── safety/                    # demo guard, kill switch, risk rejection, stale data,
│   │                              # duplicate orders, failed reconciliation, SL protection
│   ├── leakage/                   # deliberately future-dated market/news records must be invisible
│   ├── backtesting/               # golden fixtures, fixed seeds, cost-model checks
│   └── e2e/                       # full cycle against mocks (target-only: real MT5 script)
├── docs/                          # 11 specs + IMPLEMENTATION_PLAN.md + OPERATOR_MANUAL.md (M10)
├── artifacts/                     # runtime-only, gitignored (models, reports, snapshots)
└── logs/                          # runtime-only, gitignored
```

## B.4 Implementation roadmap (milestones)

Derived from `ARENA_BUILD_INSTRUCTIONS.md` §3 (authoritative sequence — unchanged), with added exit gates and effort ranges. **Effort = person-days of an experienced engineer with AI assistance; excludes operator wait time (broker account, news keys, hardware discovery). These are estimates, not measured results.**

| MS | Name | Scope | Key exit gate (must pass to proceed) | Effort |
|---|---|---|---|---|
| **M0** | Repository foundation | pyproject, lockfile, ruff/mypy/pytest, CI, package skeleton, `.env.example` hygiene (F1/R5), config validation, structured logging | CI green on lint+type+empty test suite; no secrets in tree | 2–4 d |
| **M1** | Domain contracts & safety core | Contract schemas + envelope, state machine + persistence, config validation, **kill switch, demo-only guard**, error taxonomy, confidence registry (F7) | Unit tests prove: live/ambiguous account rejected; stale/invalid input ⇒ abstention; HALTED blocks submission; restart cannot re-fire a cycle | 6–10 d |
| **M2** | Persistence & point-in-time service | Alembic migrations (10 domains), repositories/UoW, snapshots, **PointInTimeDataService**, data-quality checks | Tests prove records with event/availability time > `as_of` are inaccessible (market *and* news); corrected data doesn't rewrite history | 8–12 d |
| **M3** | MT5 read-only integration | Terminal connection, demo identification, symbol/metadata discovery, historical+live bars/ticks, **mock adapter**, no orders anywhere | Arena: full mock coverage. **Target machine: read-only connection script passes; real symbols/specs discovered and stored (operator-run; until then labeled NOT VALIDATED ON TARGET WINDOWS)** | 5–8 d + operator |
| **M4** | Agents 1–4 | A1 collection+quality flags, A2 features/regime, A3 news provider framework, A4 LLM extraction (provider port + cache + no-LLM mode) | Schema+integration tests pass; news timestamps (pub vs ingest) correct; A4 malformed output ⇒ abstain. **Blocked on D3 (news sources)** | 8–14 d |
| **M5** | Agents 5–6 | Baselines + LightGBM, metrics/calibration, decision engine with first-class NO_TRADE, walk-forward training discipline | Forecast beats-or-ties naive baselines transparently on fixed fixtures; stale/inconsistent inputs rejected; no holdout access in training code path | 8–12 d |
| **M6** | Agents 9–10 (research/evaluation) | Sequential reveal engine, frozen predictions + hashes, cost-aware broker simulator, holdout seal, reports, knowledge base | **All leakage tests pass** (future-dated records invisible to evaluated agents); A9 cannot read holdout; repeatability: same seed ⇒ identical run hash. *Precondition: D4 (history source/span), K1 performance gate* | 12–20 d |
| **M7** | Agent 8 risk engine | Deterministic sizing (Decimal), all limits, atomic enforcement (R9), single-use payload-bound approval tokens | Property-based + unit tests: limits never exceeded under concurrency; token replay/descope/expiry rejected; missing metadata ⇒ reject | 5–8 d |
| **M8** | Agent 7 demo execution | 12-point pre-order gate, `order_check`, idempotency, submit, lifecycle states, reconciliation, emergency stop, SL verification | **Entry requires approval of M1–M7 safety gates.** Mock tests: timeout ⇒ reconcile-before-retry; duplicate suppression; non-demo rejected; partial fills; SL-unconfirmed ⇒ emergency procedure. Real MT5 order test only on target machine, operator-signed | 6–12 d |
| **M9** | API & web dashboard | All 11 screens, WS/SSE updates, local auth (D6), operator controls w/ confirmation + audit, loopback default | UI cannot bypass backend gates (tested); mutating endpoints require auth+CSRF; emergency-stop semantics truthful (doesn't imply positions closed) | 12–18 d |
| **M10** | Windows packaging & commissioning | 5 PowerShell scripts, hardware detection + model profile recommendation, backup/restore, operator manual, full acceptance run | `doctor` readiness report clean on target PC; Phase 0–6 acceptance criteria in `ROADMAP_AND_ACCEPTANCE.md` executed and recorded; release gate checklist signed | 6–10 d + operator |

**Total engineering effort: ≈ 78–130 person-days (~16–26 engineer-weeks)**, before contingency. Add ~20% buffer for MT5 discovery surprises (K2) and provider integration (K6). Calendar time depends on team size and operator responsiveness (D3/D4/D8).

**Cross-cutting rules at every milestone** (from `ARENA_BUILD_INSTRUCTIONS.md` §2/§7): run format/lint/type/tests; report exact pass/fail counts; list files changed; list known limitations; update status in this plan; stop at boundaries and request approval — **especially before M8**; never represent unimplemented features as complete; label Windows/MT5/GPU integrations `NOT VALIDATED ON TARGET WINDOWS` until the operator runs them.

**Phase mapping** to `ROADMAP_AND_ACCEPTANCE.md`: M0–M1 → Phase 1 · M2–M4 → Phase 2 · M5 → Phase 3 · M6 → Phase 4 · M7–M8 → Phase 5 · M9–M10 → Phase 6 · Release gate at end of M10.

## B.5 Dependencies & compatibility risk register

| # | Dependency/compat risk | Impact | Likelihood | Mitigation / owner |
|---|---|---|---|---|
| 1 | `MetaTrader5` wheel vs Python minor version mismatch | Blocks M3/M8 | Medium | Verify matrix on target at M0; pin Python; keep mock adapter so all other work proceeds |
| 2 | TimescaleDB unavailable natively on Windows | Schema redesign late | Medium-High | Decide R2 *before* M2; design partition-friendly schema either way |
| 3 | Redis has no official Windows build | Queue/cache gap | High (if chosen naively) | R3: Postgres durable queue fallback; Memurai/WSL2 documented options |
| 4 | MT5 broker history depth insufficient for walk-forward | Blocks M6 scale | Medium | D4: define required span; provenance-tagged external import if needed; label coverage honestly |
| 5 | Historical news archive unavailable (G1) | A4 evaluation scope limited | High | R6: start news-aware evaluation at collection start; label reduced fidelity |
| 6 | No GPU → slow LLM decode | A4 latency during cycles | Medium | Model profiles (§A.6), assessment caching, no-LLM degraded mode, benchmark-before-select |
| 7 | News provider API keys/terms/rate limits (D3) | Blocks M4 | Medium | Provider interface + mock; operator selects sources early |
| 8 | Docker Desktop licensing/WSL2 on operator's PC | Infra path blocked | Low-Medium | Native installs are the default path; containers only if operator elects |
| 9 | Windows sleep/logoff/AV interference | Silent stalls | Medium | doctor detects; operator manual; fail-closed health checks; R17 |
| 10 | LangGraph API churn (if selected) | Rework | Medium | Orchestration seam keeps agents framework-free; default recommendation avoids it (R4) |
| 11 | Ollama model updates change outputs | Reproducibility drift | Medium | Pin model digest, version prompts, golden regression suite, rollback (spec §5) |
| 12 | Partial-fill/async order states diverge from model | Wrong P&L/positions | Medium | Exhaustive state mapping + reconciliation-first rule + target tests (K2) |
| 13 | **Public repository + future sensitive operational config** | Secret leakage | Low-Medium | Compensating controls §B.7: nothing sensitive ever committed; `.env`/artifacts/logs gitignored (verified: `.gitignore` covers them); operational values live outside the repo (F13) |

## B.6 Hardware requirements & optimization strategies

**Minimum (v1 target as given):** Windows 11 · Intel i7 (any recent generation) · 32 GB RAM · **SSD, ≥50 GB free** · GPU optional/unknown · network for approved market/news sources only.

**Optimization strategies (design commitments):**
1. **Model profile selection at first setup** (spec §3): detect CPU/cores, RAM, GPU/VRAM/backend, disk → recommend profile. Never hard-code model size.
2. **One resident model, bounded concurrency**: `OLLAMA_MAX_LOADED_MODELS=1`, request queue with timeout ⇒ abstain (spec §7 failure behavior).
3. **Assessment cache**: news assessment keyed by `(content_hash, model_version, prompt_version)` — makes walk-forward re-renders cheap and improves reproducibility (K1/G5).
4. **Incremental point-in-time snapshots**: append-only tables + `available_at_utc` indexes + daily boundary materialization; avoid O(n²) re-scans (K1); benchmark gate in M6.
5. **DB tuning**: dedicated tablespaces on SSD, partitioned time-series with retention jobs, `shared_buffers` 2–4 GB, tuned autovacuum; compression/retention defaults (G8) for raw ticks.
6. **Bounded worker pools** everywhere (ingest, cycles, backtest); backtest runs in configured windows; automatic entry-disable when memory/health thresholds breach (fail closed).
7. **CPU-only ML is fine**: LightGBM/sklearn need no GPU for v1 workloads (spec defers PyTorch until justified).
8. **Measurement, not assumptions**: `doctor.ps1` + `tools/benchmark_hardware.py` produce a readiness report (latency per model profile, RAM headroom, disk throughput). All numbers in the budget table are *estimates to be confirmed by that report*.

## B.7 Security & trading-risk considerations

### B.7.1 Repository visibility (operator decision — recorded)

**The repository is PUBLIC and must remain PUBLIC.** This plan makes no recommendation to change visibility. The README's original sentence advising privacy is left unmodified (specification freeze) and is recorded as divergence F13. Compensating controls that make public visibility safe:

- No credentials, API keys, broker passwords, account numbers, or personal data ever committed (README/MASTER rule, already satisfied — verified in fresh fetch: no secrets in any file).
- `.env` and all operational configuration with sensitive values are gitignored (`.gitignore` covers `.env*`, keys, DB files, logs, artifacts, model weights — verified).
- Secrets live only in environment variables / Windows Credential Manager; CI uses no production secrets.
- Broker account identity checks use runtime inspection, never committed account numbers.
- Any future private operational fork is an *optional operator convenience*, not a project requirement — not recommended, not required.

### B.7.2 Trading-risk controls (spec-mandated, implementation approach)

1. **Demo-only, structurally**: `TRADING_MODE=demo` config + `account_info.trade_mode == DEMO` verified at startup *and immediately before every order*; ambiguous/changed account ⇒ reject; `LIVE_TRADING_ENABLED=true` tripwire aborts startup (R5); automated tests prove live/unknown states rejected; **no live switch exists in code, even hidden**.
2. **Separation of powers**: A6 proposes → A8 approves (single-use token bound to hash of exact payload: account, symbol, volume, SL, TP, expiry) → A7 alone submits after the 12-point pre-order gate. Enforced by import-linter: only `adapters/mt5` imports `MetaTrader5`; only A7's execution service reaches `orders.py`.
3. **Fail closed**: kill switch default ON; missing/stale critical input ⇒ `NO_TRADE`; DB/Redis/Ollama/MT5/clock unhealthy ⇒ no new entries; unexpected shutdown ⇒ execution disabled pending health check + reconciliation.
4. **Order lifecycle safety**: persist state before/after side effects; idempotency keys with unique index; **never blind-retry a timeout — reconcile with broker history first**; `UNKNOWN` state is first-class; SL acceptance verified or emergency procedure (never silently unprotected).
5. **Emergency controls**: disable entries, cancel eligible pendings, emergency stop (blocks new orders only — UI must not imply positions were closed), explicit audited close-positions operation.
6. **Deterministic risk**: Decimal math, contract-size/tick-value/FX-conversion correctness, missing metadata ⇒ reject, atomic limit enforcement (R9), property-based tests proving limits cannot be exceeded.

### B.7.3 Security controls

- Loopback binding by default; remote access opt-in and out of v1 scope; Postgres/Redis/MT5 ports never exposed (firewall guidance in operator manual).
- Local auth for mutating dashboard actions + CSRF protection + server-side validation + rate limiting; no direct order placement from the frontend.
- Secrets in env vars / Windows Credential Manager only; log redaction; least-privilege DB roles (API role: no DDL; evaluation role: read-only scoped capabilities; migration role separate).
- Dependency pinning + lockfile + `pip-audit`/Dependabot; no untrusted binary downloads in scripts (spec §3); operator confirmation before model downloads.
- Append-only audit trail for every input snapshot, forecast, decision, token, order, fill, error, config/model version (spec §9); correlation IDs end-to-end.
- Public-repository hygiene per §B.7.1.

## B.8 Testing & validation strategy

**Test pyramid (all deterministic, fixed seeds, exact counts reported per milestone):**

| Layer | Contents | Runs where |
|---|---|---|
| **Unit** | Every indicator formula, risk calculation (Hypothesis property tests: risk ≤ limit, volume broker-compliant, rounding policy), state transitions, token lifecycle, staleness logic, config validation | CI (Linux) + Windows |
| **Contract** | Versioned envelope schemas; provider interfaces; mock fidelity vs port specs; snapshot of schema versions | CI |
| **Integration** | Repositories + Alembic against real PostgreSQL (CI service container), UoW/row-lock concurrency, API routes, MT5 **mock** adapter (fills, rejects, partials, timeouts), Ollama mock + (target) live Ollama smoke | CI + target |
| **Safety** | Demo-guard rejection matrix (live/unknown/switched account), kill switch/HALTED, risk rejections, stale-data abstention, duplicate idempotency, failed reconciliation, SL-unconfirmed emergency path, token replay | CI + target |
| **Leakage** | Deliberately future-dated bars/news/corrections must be invisible to agents under evaluation; freeze-before-reveal ordering; A9 holdout access attempts must fail; purge/embargo correctness | CI |
| **Backtesting** | Golden fixtures with fixed seeds: cost model, margin/volume executability (incl. $100-balance non-executable reporting), metric correctness vs hand-computed values | CI |
| **E2E (mock)** | Full cycle: data→…→reconciliation with mock MT5/LLM/news; restart-safety (no duplicate orders) | CI |
| **Target validation (operator-run)** | MT5 read-only discovery (M3), real demo order + SL verification + timeout drills (M8), Windows scripts, hardware benchmark, full acceptance run (M10) — produces a signed report; **until executed, every item is labeled `NOT VALIDATED ON TARGET WINDOWS`** | Windows 11 PC |

**Explicitly forbidden:** fabricating test results; claiming broker/GPU/backtest validation that hasn't run; presenting illustrative numbers as measured (spec §8 of backtesting protocol). CI runs the cross-platform suite; Windows-only pieces (PowerShell, `MetaTrader5` import smoke) run in an optional Windows CI job and mandatorily on the target machine.

**Validation cadence:** every milestone ends with the reporting format of `ARENA_BUILD_INSTRUCTIONS.md` §7 and a stop-for-approval at boundaries — with a hard stop before M8 (real order submission) and before M10 (commissioning sign-off).

## B.9 Estimated complexity & major technical challenges

| Challenge | Complexity | Why it's hard | Plan |
|---|---|---|---|
| 1. Point-in-time walk-forward correctness **and** performance | ★★★★★ | Leakage is invisible in results until it isn't; naive reveal is O(n²) | Separate evaluator/agent capabilities (interface-level, not prompt-level), leakage test suite as M6 gate, snapshot design + benchmark gate (K1) |
| 2. MT5 integration realism | ★★★★☆ | Async states, partial fills, symbol/filling/stops quirks, terminal lifecycle | Thin adapter, exhaustive state map, reconcile-before-retry, mock-first, target checklist (K2) |
| 3. Deterministic risk + atomic limits under concurrency | ★★★★☆ | Decimal/FX/tick-value math + race conditions across parallel cycles | Serialized risk actor + DB locks (R9), property tests (K7) |
| 4. LLM reliability/reproducibility in A4 | ★★★☆☆ | Malformed output, drift, nondeterminism vs audit requirements | Schema-validated JSON, abstain path, pinned digests, cached frozen outputs (G5/K4) |
| 5. Single-box resource management | ★★★☆☆ | Contention can starve safety-critical checks | RAM budget, one model, health-driven fail-closed, scheduled heavy phases (K3) |
| 6. News archival/licensing for evaluation | ★★★☆☆ | Historical ingested_at doesn't exist pre-collection | R6/D4 options; honest fidelity labels (G1) |
| 7. Dashboard scope (11 screens) + auth | ★★★☆☆ | Large surface, easy to accidentally build a bypass | OpenAPI-generated client, backend-only gates, UI-cannot-bypass tests (M9) |
| 8. Windows operations (sleep, AV, terminal session, scripts) | ★★☆☆☆ | Un-glamorous but where real systems fail | doctor.ps1, idempotent scripts, commissioning checklist (K5) |
| 9. Registry/promotion machinery (G4) | ★★☆☆☆ | Immutable versions + aliases + human approval + rollback | Design in M5/M6, alias service single-writer |
| 10. Overall: **10 agents + backtester + dashboard on one milestone plan** | ★★★★☆ | Breadth, not depth, is the schedule risk | Strict milestone gates, mock adapters decouple parallel work, contracts-first |

**Honest overall assessment:** this is a *multi-month, professional-grade platform* — roughly 4–6 calendar months for a single senior engineer with AI assistance and responsive operator input, or 2–3 months with 2 engineers, assuming no broker/data surprises. The specs' milestone sequencing (evaluation before execution) is correct and should not be compressed.

## B.10 Recommended changes to the existing specifications

> **⚠️ NON-BINDING RECOMMENDATIONS — NOT PART OF THE APPROVED SPECIFICATIONS.**
> R1–R18 are proposals only. **None have been applied.** All existing specification documents remain byte-identical to the fresh fetch (SHA-256 verified, §0). Each requires explicit operator approval; until approved, the specifications as written govern.

| ID | Recommendation | Rationale | Affected doc |
|---|---|---|---|
| **R1** | Pin Python to 3.11.x at M0; hard-verify `MetaTrader5` wheel matrix at M3 on target | Removes ambiguity (F6) while staying spec-compliant | SYSTEM_ARCHITECTURE §7 |
| **R2** | v1 default = **native PostgreSQL with declarative partitioning**; TimescaleDB becomes conditional on a verified Windows deployment path (operator choice) | Removes the largest infrastructure unknown before M2 (F3) | MASTER §2, DATA §2 |
| **R3** | Define the **no-Redis operation mode** (Postgres-backed durable queue + in-process scheduler); document Memurai/WSL2 as the Redis options | Makes "optional but recommended" operationally real (F4) | MASTER §2 |
| **R4** | Orchestration decision: **custom persisted state machine behind a port (architect's recommendation)** vs LangGraph — operator picks (D1) | Both are spec-legal; decision unblocks M1 design (F5) | MASTER §2 |
| **R5** | `LIVE_TRADING_ENABLED` becomes a **tripwire** (value `true` ⇒ fatal startup error) or is removed | Reconciles `.env.example` with the no-override rule (F1) | .env.example, TRADING §1 |
| **R6** | Adopt an explicit **news backtest policy** (recommended: news-aware evaluation starts at first real collection date; any historical archive mode labeled reduced-fidelity) | Closes the biggest evaluation-scope gap (G1) | BACKTESTING §3 |
| **R7** | Adopt an explicit **historical market data policy**: required history span per instrument/timeframe, MT5-depth limits acknowledged, provenance-tagged external import allowed if operator approves | Unblocks M6 sizing (G2) | DATA §3, BACKTESTING §4 |
| **R8** | Add a **scheduling/cadence** section (cycle interval, news poll, reconciliation, health cadence, staleness thresholds with defaults) | Missing requirement (G3/G7) | MASTER or SYSTEM_ARCHITECTURE |
| **R9** | Specify the **concurrency model** for risk limits: serialized risk decisions (single actor) + DB transactional second line | Makes "atomically" implementable (F9) | TRADING §3 |
| **R10** | Add **account position mode (hedging/netting) and trade mode** to discovered account/broker metadata | Real MT5 account attribute affecting lifecycle (G6) | DATA §2, TRADING §4 |
| **R11** | Define **daily-boundary time** for loss caps (recommend broker server time, recorded + converted to UTC for audit) | Needed for BTCUSD 24/7 vs FX sessions (F8) | TRADING §3 |
| **R12** | Add top-level `web/` to the repository layout; clarify `app/dashboard/` = backend endpoints | Frontend had no home (F2) | SYSTEM_ARCHITECTURE §4 |
| **R13** | Fix dashboard auth mechanism (first-run generated admin token → HttpOnly session cookie + CSRF) | Removes ambiguity (F10) | WEB_DASHBOARD §5 |
| **R14** | Add **LLM reproducibility policy**: temperature 0/seed where supported, persist redacted raw request/response + prompt version, freeze outputs as the auditable record | Closes G5; spec demands full auditability | LOCAL_AI §5 |
| **R15** | Define v1 alerting channel: dashboard banner + structured log + Windows notification (email/Telegram later) | "Alert the operator" had no channel (F12) | TRADING §6 |
| **R16** | Add **performance acceptance targets** (walk-forward runtime per fold, API p95, ingest throughput) — numbers to be agreed with operator | Makes acceptance objective (G9) | ROADMAP |
| **R17** | Doctor/startup detects **sleep/hibernate and clock skew**; warn/optionally prevent sleep while running | Real single-box failure mode (F11/K8) | WINDOWS_DEPLOYMENT §3 |
| **R18** | Define **retention defaults** (ticks/news/derived) and **CI split** (Linux cross-platform vs Windows-only jobs) | Housekeeping gaps (G8/G10) | DATA §5, ARENA §5 |

## B.11 Original decision briefs D1–D8 — historical; superseded by operator record

> This section preserves the original options and trade-offs for audit history. It is no longer an open-decision checklist. The binding current decisions are in §§B.14–B.21; use those records where wording or status differs.

### D1 — Orchestration framework (needed before M1)
**What it is:** the code that runs the decision cycle step by step — moves the pipeline from DATA_CHECK through EXECUTION, persists where it stopped, and handles timeouts/retries/crashes so a restart never repeats an order.
**Option A — custom persisted state machine (recommended):** a small (~300-line) purpose-built runner whose every transition lives in our own code and in a PostgreSQL table we control.
- *Pros:* every edge auditable and unit-testable; zero external dependency/churn; matches the spec's simple linear cycle; easiest to prove "restart cannot re-fire an order."
- *Cons:* we implement checkpoint/retry/cancellation plumbing ourselves (~modest extra effort in M1).
**Option B — LangGraph:** a popular framework providing durable checkpoints, retries, streaming, human-in-loop out of the box.
- *Pros:* mature primitives; less plumbing; spec explicitly allows it.
- *Cons:* extra dependency with fast-moving APIs; some transitions live inside the framework, which complicates safety audits and debugging of a fail-closed system.
**Trade-off summary:** audit simplicity + control (A) vs faster start + features (B). Both remain spec-compliant; the `OrchestratorPort` seam means the choice is reversible later.
**Recommendation: Option A**, adopting LangGraph later only if its primitives prove valuable.

### D2 — Database/cache deployment (needed before M2)
**What it is:** how PostgreSQL (mandatory) and the optional Redis run on your single Windows PC.
**Option A — native PostgreSQL only, no Redis in v1 (recommended):** install Postgres directly on Windows; implement the small job/queue needs with a Postgres table + in-process scheduler.
- *Pros:* fewest services/installers; simplest startup/backup/debugging; no licensing/WSL2 questions; Redis was "optional" in the spec anyway.
- *Cons:* we write a small durable queue ourselves; no Redis pub/sub performance (not needed at v1 scale).
**Option B — native PostgreSQL + Memurai:** add Memurai (Windows-native, Redis-protocol-compatible) for queues/cache.
- *Pros:* real Redis semantics without Docker; drop-in later if Redis is justified.
- *Cons:* one more service to install/monitor; community edition has limits worth reading first.
**Option C — Docker/WSL2 stack (PostgreSQL ± TimescaleDB + Redis):** containers for everything.
- *Pros:* closest to "Timescale + Redis where supported"; reproducible; Linux-parity.
- *Cons:* requires WSL2 virtualization + Docker Desktop (license free only for personal/small-business use); more RAM overhead and failure modes; heaviest path for one workstation.
**Recommendation: Option A** for v1 (with the spec's Redis path documented as an opt-in later — aligns with R2/R3).

### D3 — News sources (needed before M4)
**What it is:** which real-world news feeds Agent 3 is allowed to pull from (the "source allowlist"). No source can be invented; provider terms and rate limits must be respected; keys must never enter the repo.
**Options:** (a) official/central-bank/RSS-calender feeds — free, no keys, low volume, but narrower coverage; (b) commercial/free-tier news APIs — broader coverage, require operator-signed keys and careful terms review; (c) defer: build A3/A4 against the mock provider until you pick sources (M4 itself is not blocked; real-data collection starts later).
**Trade-offs:** coverage vs cost/licensing/complexity; waiting on paid keys can stall progress, which the mock path avoids.
**Recommendation: start with (a) official allowlisted feeds + the provider interface, adopt (b) selectively later; keep (c) as the fallback so M4 never blocks.** Final list = your approval.

### D4 — Historical data source & evaluation span (needed before M6)
**What it is:** where the years of backtest data come from, and how far back the walk-forward must go.
**Option A — MT5 broker history only (recommended for v1):** same source as live; zero extra cost; automatically matches broker symbols/specs.
- *Cons:* depth-limited (especially M1/ticks; BTCUSD CFD history can be short); broker gaps not under our control.
**Option B — MT5 + approved external import (CSV/vendor) with provenance:** deeper history.
- *Pros:* enables longer studies. *Cons:* cost/licensing; symbol mapping and calibration risk vs the broker's feed; extra quality-control work.
**News sub-policy (part of D4):** recommended = news-aware evaluation starts at the first real collection date (R6); any historical news archive is optional later and would be labeled reduced-fidelity.
**Trade-off:** depth/coverage vs cost and fidelity risk.
**Recommendation: Option A with an explicitly agreed minimum span per instrument** (e.g., "≥2 years where the broker provides it"), revisiting Option B only if depth proves insufficient. Suggested span is a placeholder for your approval (see D7).

### D5 — GPU / model profile (needed before M4 default-model selection; finalized at M10)
**What it is:** which local LLM size to run — depends on GPU/VRAM that is currently unknown.
**Options:** no-GPU CPU profile (≤3B extraction + ≤8B research, concurrency 1) · NVIDIA 6–8 GB (7–8B Q4) · NVIDIA ≥12 GB (8–14B Q4).
**Trade-off:** speed/quality vs RAM/latency. CPU-only is fully viable for v1's news workload at low volume; larger models improve Agent 9 summarization quality, not trading decisions (LLMs never size/approve orders).
**Recommendation: decide only after `doctor.ps1` hardware discovery + a latency/structured-output benchmark on the target PC** (the spec mandates benchmark-before-select). Default provisionally to the CPU-safe profile until measurements exist. No decision is needed from you today.

### D6 — Dashboard authentication (needed before M9)
**What it is:** how the local web UI proves you're the operator before allowing stop/entry-toggle/config changes.
**Option A — first-run generated admin token → HttpOnly session cookie + CSRF (recommended):** `start.ps1`/setup prints a one-time local token; browser session issued after login; CSRF token on mutations.
- *Pros:* simple, loopback-friendly, testable, no OS coupling.
- *Cons:* token must be stored safely by the operator (password manager).
**Option B — Windows integrated authentication:** ties login to your Windows session.
- *Pros:* no extra password. *Cons:* browser/NTLM quirks on loopback, harder to automate/test, more coupling.
**Trade-off:** simplicity/testability vs OS convenience.
**Recommendation: Option A.**

### D7 — Backtest depth & performance targets (needed before M6; numbers agreed with you)
**What it is:** concrete acceptance numbers — how many years of history per instrument, and how long a walk-forward fold may take (plus API latency targets for the dashboard).
**Why it's needed:** makes "acceptance" objective (G9/R16) instead of vibes; also caps hardware risk (K1/K3).
**Suggested defaults (placeholders for your approval — NOT decided):** ≥2 years of M1/M5 bars per instrument where available; ≤4 hours per full walk-forward fold on the target PC; dashboard API p95 < 500 ms; data-ingest lag < 5 s in normal operation.
**Recommendation: adopt or amend these numbers explicitly** when approving M6.

### D8 — Delivery mode (needed now)
**What it is:** how we run the engagement — solo vs team, review cadence, calendar expectations.
**Options:** (a) solo senior engineer + AI assistance with approval at every milestone boundary (as the build instructions require); (b) two engineers, parallelizing dashboard vs core, ~halving calendar time; (c) fixed calendar deadline with scope trade-offs.
**Trade-offs:** cost/coordination vs speed; milestone-approval pauses vs autonomy.
**Recommendation: Option (a)** — matches the specified stop-for-approval workflow and this plan's effort ranges (4–6 months solo; 2–3 months with two engineers).

## B.12 What has and has not been tested (honesty checklist)

### Verified in this revision (v1.1) — actual commands, actual results
- ✅ Fresh clone from `https://github.com/DeadBotKing/AI_Trading_System.git` (full, non-shallow) — succeeded; HEAD `f305939aef35b6712cdcd76d5dc1ee876489c184`.
- ✅ Full commit history enumerated: **15 commits**, single branch `main`, no tags, clean working tree.
- ✅ File structure enumerated: 15 files; no code directories present.
- ✅ Content identity: `diff -r` fresh fetch vs v1.0-read copies → zero differences; SHA-256 recorded for all 14 documents.
- ✅ README and all 11 specifications re-read/re-verified from the fresh fetch.
- ✅ Secrets scan by inspection: none found; `.gitignore` covers `.env*`, keys, DB files, logs, artifacts, model weights.

### Not tested / not validated (nothing below has been executed)
- ❌ **No implementation code exists or has been written** — this authorization covers inspection and documentation only.
- ❌ No MT5 terminal connection, symbol discovery, account inspection, or order flow — `NOT VALIDATED ON TARGET WINDOWS` until the operator runs M3/M8 checks.
- ❌ No PostgreSQL/Redis/Ollama installation or query execution; no Windows PowerShell scripts exist or have run.
- ❌ No backtest, no LLM benchmark, no GPU/RAM measurement (GPU unknown; all hardware figures are documented estimates).
- ❌ No test suite exists yet; **no test results are claimed anywhere in this document.**
- ❌ No integration, performance, or security validation of any component — these are scheduled as milestone exit gates (§B.4, §B.8).
- ❌ No profitability claim of any kind.

## B.13 Approval and authorization status (updated 2026-12-18)

1. [x] Repository visibility decision recorded: **PUBLIC**; no privacy change is proposed.
2. [x] Operator planning decisions D1–D9 recorded in §§B.14–B.21.
3. [ ] Cross-document specification changes identified in §B.22 reviewed and separately approved before those baseline documents are edited.
4. [ ] Any remaining recommendations R1–R18 explicitly accepted, amended, or rejected where they affect implementation; recommendations are not silently treated as approved.
5. [ ] Milestone roadmap M0–M10 and effort estimates explicitly accepted.
6. [ ] Explicit authorization to begin **M0 (Repository foundation)**. Approval must remain milestone-gated, with a hard stop and fresh operator approval before M8 demo execution.

**Current state:** D1–D9 are planning approvals only. M0 has **not** been authorized, and no implementation code may be written until the operator explicitly authorizes it.


## B.14 Operator decision record (v1.3 — 2026-12-17)

The following decisions were explicitly confirmed by the operator. They are binding planning inputs for Arena, but do not by themselves authorize implementation code.

### D1 — Orchestration: APPROVED
- Use a custom persisted finite state machine (FSM); persist transitions/checkpoints in PostgreSQL.
- Agents remain independent modules; the FSM coordinates them.
- Persist before and after external side effects; use idempotency keys.
- If an MT5 submission outcome is unknown (for example, timeout), never blindly retry; reconcile broker orders/deals/positions first.
- Keep an `OrchestratorPort` abstraction to allow a future LangGraph migration.
- The earlier "~300-line" estimate is illustrative only, not a size or effort commitment.

### D2 — Database/cache: APPROVED
- Use native PostgreSQL on Windows 11 as the primary database.
- No Redis in v1; use a PostgreSQL-backed durable queue and an in-process scheduler.
- TimescaleDB is not mandatory at project start; evaluate later only if a concrete need exists and a reliable Windows deployment path is verified.
- Keep the data-access layer isolated from agent business logic. PostgreSQL backups will use native tools and Windows Task Scheduler.
- SQLAlchemy remains an architectural proposal, not a separately approved requirement.

### D3 — News sources: APPROVED WITH ACCESS/LICENSING CHECK
- Start with official/free allowlisted sources (central banks, official economic/statistical releases, and permitted RSS feeds) behind a provider interface.
- Use mock news data during development until real providers are connected. Commercial APIs may be added selectively after terms, licensing, rate limits, and cost are reviewed.
- Forex Factory is explicitly requested and included as a candidate source. The operator clarified that "Forever News" was a typing error meaning "Forex Factory."
- Automated Forex Factory ingestion is conditional on verifying a permitted access method and applicable terms. Do not assume a public developer API or unrestricted scraping; do not bypass paywalls, access controls, or rate limits. If permitted automated access is unavailable, treat it as a manually consulted reference and use approved alternative feeds for automated ingestion.
- Agent 3 records both `published_at` and `ingested_at`, source identity, deduplication, and correction metadata to prevent look-ahead leakage. News is contextual evidence, not an autonomous order signal.

### D4 — Historical market data: APPROVED — OPTION A
- Initial v1 source: MT5 broker history only, matching the broker feed intended for demo execution.
- Instruments: EURUSD, XAUUSD, BTCUSD. Actual broker symbol aliases must be discovered, not assumed.
- During MT5 read-only discovery, inventory each instrument's available history start/end, timeframes, bar/tick depth where available, missing intervals, duplicates, timestamp conventions, and data-quality limitations.
- Do not claim that a suggested history span (for example, two years) is available until measured on the selected broker.
- If broker history proves insufficient, Arena must propose any external dataset separately, including source, license/terms, symbol mapping, provenance, and reconciliation plan. Do not silently merge feeds.
- Option A selects the initial source only; the minimum backtest history span remains OPEN under D7.

### Current decision status (updated 2026-12-18)
- D1–D4: approved and recorded above.
- D5: CPU-first, GPU-optional approved; exact model/runtime remains deferred to hardware discovery and benchmark (§B.17).
- D6: loopback-only by default, username/password authentication, LAN disabled by default (§B.19).
- D7: target at least three years; use maximum usable MT5 broker history if less is available, with limitations reported (§B.20).
- D8: installable Windows application with incremental, failure-safe updates and persistent-data protection (§B.21).
- D9: ten logically independent agents using shared local-LLM serving with controlled concurrency (§B.18).

### Authorization boundary
D1–D9 are planning decisions only. They do not authorize Arena to write implementation code. Explicit operator authorization is still required before M0. Existing baseline specification documents remain unchanged in this revision.


## B.15 Secondary development machine — operator-reported inventory (2026-12-17)

The operator reports having a second laptop that may be used for development, testing, or benchmark comparison. These specifications are preliminary and have not yet been independently verified on the device.

| Item | Reported value | Verification status |
|---|---|---|
| Manufacturer / model family | HP Workstation G3, 17-inch | Operator-reported; exact product variant not yet confirmed |
| CPU | Initially reported as Intel Core i5, 8th generation; operator subsequently said the CPU model/generation may have been recalled incorrectly | **Unverified — do not use for compatibility or performance assumptions** |
| RAM | 16 GB | Operator-reported; not yet verified |
| Operating system | Windows 11 | Operator-reported; edition/build not yet verified |
| GPU / VRAM | Unknown | Pending Task Manager hardware discovery |
| Storage type / capacity | Unknown (SSD vs HDD not yet confirmed) | Pending device inspection |

**Engineering treatment:** keep this laptop as a candidate secondary/alternate host. Do not assume it can run the complete 10-agent stack or a particular local LLM until the exact CPU, GPU/VRAM, RAM availability, and storage are checked and a target-machine benchmark is run. This inventory does not change the primary workstation assumptions, approved architecture, or implementation authorization boundary.



## B.16 Primary workstation GPU — operator-reported inventory (2026-12-17)

The operator reports that the primary development workstation uses an NVIDIA GPU with 2 GB of graphics memory. The exact GPU model and whether the reported 2 GB is dedicated VRAM have not yet been verified.

| Item | Reported value | Verification status |
|---|---|---|
| GPU vendor | NVIDIA | Operator-reported |
| GPU memory | 2 GB | Operator-reported; dedicated VRAM not yet verified |
| Exact GPU model | Unknown | Pending hardware discovery |

**Engineering treatment:** do not select a local LLM based on this preliminary figure. Treat the GPU as a low-VRAM device until its exact model and dedicated memory are confirmed. CPU inference and a small quantized model remain candidate fallback profiles; benchmark before selecting the runtime/model. This entry is an inventory note, not approval of a model or a change to the architecture.


## B.17 Local AI hardware strategy — operator decision (2026-12-18)

### D5 — Inference hardware strategy: APPROVED — CPU-FIRST, GPU-OPTIONAL

The operator approved designing and validating the v1 local-AI path for CPU inference using system RAM as the baseline. GPU acceleration must remain an optional capability that can be enabled later if compatible hardware is available and benchmarks justify it.

Engineering requirements:
- Agent/business logic must not depend directly on CUDA, a specific GPU vendor, or GPU-only libraries.
- Keep model serving behind a provider/runtime abstraction so CPU and GPU execution are configuration/runtime choices, not agent rewrites.
- CPU-only operation must remain supported and tested as the baseline.
- GPU acceleration may be enabled through configuration after hardware/backend compatibility checks.
- Detect available accelerator capabilities and report the actual execution placement; do not assume that a detected GPU is compatible or has sufficient VRAM.
- If GPU initialization or allocation fails, fall back to CPU where the runtime supports safe fallback; otherwise fail clearly without disrupting deterministic risk controls or order-safety gates.
- Benchmark CPU baseline first, then compare optional GPU acceleration using the same model, quantization, context, prompts, and workload.
- Do not select a final LLM or promise throughput until target hardware discovery and repeatable benchmarks are complete.

Ollama is a candidate local model runtime, not a locked requirement. Its documented runtime can report CPU/GPU placement and supports mixed placement on compatible hardware; exact GPU support depends on model, driver, and device compatibility.

**Authorization boundary:** D5 records the hardware strategy only. It does not select a final model, authorize implementation code, or authorize live trading.

## B.18 Agent isolation with shared local-LLM serving — operator decision (2026-12-18)

### D9 — Agent execution and LLM resource strategy: APPROVED

The operator approved keeping the ten agents as logically independent specialists while managing local LLM inference through a shared serving layer, rather than loading ten separate model instances by default.

Engineering requirements:
- Preserve each agent's own responsibility, inputs/outputs, state, permissions, and audit trail.
- Route LLM requests through a shared local model-serving/provider layer.
- Reuse a loaded model instance where supported; control concurrency and queue requests to respect CPU/RAM limits.
- Do not assume all ten agents execute simultaneously. Orchestration schedules work according to dependencies, priority, and resource limits.
- Keep deterministic workloads (market-data collection, indicators, forecasting baselines, risk calculations, order validation, execution, and backtesting) in their appropriate non-LLM services.
- Apply per-agent prompt/context boundaries and validate structured outputs before downstream use.
- Shared inference must not imply shared agent authority: only the designated execution agent may submit MT5 orders, and the independent deterministic risk gate remains mandatory.
- Support later scaling to multiple model instances or GPU-backed workers only if profiling demonstrates a need; this is not a v1 requirement.

**Authorization boundary:** D9 approves the resource-management architecture only. It does not select a final LLM, authorize implementation code, or authorize live trading.

## B.19 Dashboard security — operator decision (2026-12-18)

### D6 — Dashboard authentication and network exposure: APPROVED

The operator approved the following v1 dashboard security baseline:
- Bind the dashboard/API to loopback by default; it is accessible only from the local machine.
- Require authentication with a username and password.
- Keep LAN/network access disabled by default.
- Any future LAN access must be an explicit configuration change, documented and protected by appropriate authentication and transport/network controls.
- Do not expose the dashboard/API directly to the public internet in v1.
- Store password verifiers securely using an established password-hashing scheme; never store plaintext passwords.
- Keep session handling, CSRF protections where applicable, secret storage, and authentication tests within the security implementation scope.

**Authorization boundary:** D6 approves the dashboard security policy only. It does not authorize implementation code, remote exposure, or live trading.

## B.20 Backtest history depth — operator decision (2026-12-18)

### D7 — Minimum backtest history and shortfall handling: APPROVED

The operator approved a target of at least three years of historical market data for initial backtesting, subject to actual availability from the selected MT5 broker.

If fewer than three years are available:
- Use the maximum usable history actually retrievable from the selected MT5 broker for each instrument/timeframe, rather than refusing to run solely because the three-year target is unmet.
- Measure and record the actual available start/end timestamps, usable duration, gaps, and data-quality limitations.
- Clearly label results as constrained by the available sample; do not imply that a two-year (or shorter) test satisfies the three-year target.
- Do not fabricate, extrapolate, or silently supplement missing history. Any external data source requires a separate proposal and approval, including licensing, symbol mapping, provenance, and feed-reconciliation controls.
- Preserve point-in-time evaluation, chronological walk-forward testing, realistic trading costs, and an untouched final holdout within the available dataset. The holdout must remain inaccessible to the research/learning agent during candidate development.

If more than three years are available, retain the measured availability and select the test window under the documented backtesting protocol; do not discard data without recording the rationale.

**Authorization boundary:** D7 approves the history-depth policy only. It does not authorize implementation code, external data ingestion, or live trading.

## B.21 Delivery, installation, and update strategy — operator decision (2026-12-18)

### D8 — Windows delivery and maintainable updates: APPROVED

The operator approved delivery of v1 as an installable Windows 11 application, with a low-friction update path for bug fixes and future features. Updates must not require uninstalling the whole system, deleting user data, or repeating the initial setup.

Engineering requirements:
- Provide a versioned installer/package and a documented update mechanism.
- Separate application code/binaries from persistent user data, configuration, logs, database files, model files, and user-managed artifacts. Updates must not overwrite or delete these persistent assets.
- Preserve environment-specific settings and secrets during updates; never package secrets into installers or source control.
- Support controlled application/service shutdown and restart during update; do not replace files while processes are actively using them.
- Include database schema migrations with explicit version tracking, pre-update backup, compatibility checks, and a documented recovery path.
- Make updates failure-safe: verify package integrity before applying; if an update fails, restore the previous application version where feasible and retain the user's data.
- Provide a clear backup/restore procedure and test update scenarios, including interrupted updates and migration failures.
- Support incremental releases (bug fixes and feature additions) without requiring a full reinstall. A full installer may still be used for first installation or exceptional recovery.
- Do not silently force updates while a demo trade or other critical operation is in progress. Coordinate updates with the orchestrator and require a safe maintenance state.
- Keep update delivery compatible with the local-first deployment model; network access may be used to check/download approved releases, but the application must not depend on a cloud AI service.

**Authorization boundary:** D8 approves the delivery and update policy only. It does not authorize implementation code, automatic deployment without operator control, or live trading.

## B.22 Cross-document consistency audit — 2026-12-18

The following baseline documents were updated in separate, file-scoped commits to propagate the approved D1–D9 decisions. The current text was fetched back from GitHub after each update.

| Topic | Documents reconciled | Final status |
|---|---|---|
| D2 — Database and queue | `MASTER_SPECIFICATION.md`, `SYSTEM_ARCHITECTURE.md`, `WINDOWS_DEPLOYMENT.md`, `DATA_AND_DATABASE.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned.** PostgreSQL-backed durable queue and in-process scheduler; Redis is not a v1 dependency or setup/health-check requirement. TimescaleDB remains optional. |
| D5 — Inference hardware | `MASTER_SPECIFICATION.md`, `LOCAL_AI_INFRASTRUCTURE.md`, `SYSTEM_ARCHITECTURE.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned.** CPU-only inference is the baseline; GPU is optional, compatibility-checked and benchmark-gated. |
| D9 — Ten agents / shared inference | `MASTER_SPECIFICATION.md`, `SYSTEM_ARCHITECTURE.md`, `LOCAL_AI_INFRASTRUCTURE.md`, `AGENTS_SPECIFICATION.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned.** Ten logically independent agents use shared local inference with bounded queues/concurrency; state, permissions and order authority remain isolated. |
| D6 — Dashboard security | `MASTER_SPECIFICATION.md`, `SYSTEM_ARCHITECTURE.md`, `WEB_DASHBOARD.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned.** Username/password authentication, loopback by default, LAN disabled unless explicitly enabled, password hashing and session/CSRF controls. |
| D7 — History depth | `MASTER_SPECIFICATION.md`, `BACKTESTING_PROTOCOL.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned.** Three-year target; use maximum usable MT5 broker history if less is available and report actual coverage/limitations. No fabricated or silently merged data. |
| D8 — Installer and updates | `MASTER_SPECIFICATION.md`, `SYSTEM_ARCHITECTURE.md`, `WINDOWS_DEPLOYMENT.md`, `ROADMAP_AND_ACCEPTANCE.md` | **Aligned at specification level.** Incremental updates, persistent-data separation, integrity checks, pre-migration backup, migration tracking, safe maintenance state, recovery/rollback and acceptance tests are specified. Implementation and target-machine validation remain outstanding. |
| D1 — FSM | `MASTER_SPECIFICATION.md`, `SYSTEM_ARCHITECTURE.md` | **Aligned at specification level.** Persisted FSM, PostgreSQL checkpoints and idempotent/reconciled external side effects. |
| D3/D4 — News and MT5 history | Existing news/data/backtest specifications plus approved decision records | **Aligned at planning level.** Provider terms and broker-specific data availability still require target/provider validation. |

### Files updated in this documentation reconciliation

- `docs/MASTER_SPECIFICATION.md`
- `docs/SYSTEM_ARCHITECTURE.md`
- `docs/WINDOWS_DEPLOYMENT.md`
- `docs/LOCAL_AI_INFRASTRUCTURE.md`
- `docs/AGENTS_SPECIFICATION.md`
- `docs/WEB_DASHBOARD.md`
- `docs/BACKTESTING_PROTOCOL.md`
- `docs/ROADMAP_AND_ACCEPTANCE.md`
- `docs/DATA_AND_DATABASE.md`

The updates above are documentation-only. They do not constitute implementation, test execution, installation, MT5 integration, model benchmarking or proof of runtime behavior. The historical v1.1 repository-verification narrative in §0/§B.12 remains a record of that earlier review, not a fresh validation of application behavior.

### Review conclusion and authorization boundary

The approved decisions D1–D9 are now propagated into the relevant baseline specifications. The previously identified D2 Redis conflict and D8 update-specification gap have been reconciled at the documentation level. No architectural redesign of the ten-agent system is indicated by this review.

**No application code, tests, integrations, installers or updater had been implemented as of this audit.** The operator authorized M0 under section B.23 and subsequently authorized M1 on 2026-12-20 under section B.26. Implementation must remain within the currently authorized milestone.
---
*End of document. Status: DRAFT v1.5 — approved decisions propagated, documentation audit reconciled, and M0 authorized by the operator under B.23. M1+ remain unauthorized.*

## B.23 Operator authorization — M0 repository foundation (2026-12-18)

The operator explicitly approved proceeding with M0 after review of draft v1.5.

**Authorization scope:** M0 — repository foundation only.

Arena may now inspect the latest default-branch state and implement only the M0 tasks defined in this plan and the reconciled baseline specifications. Arena must:
- pull/fetch the latest repository state before making changes;
- preserve the existing public repository visibility and all approved D1–D9 decisions;
- keep changes limited to M0 scope, with small, reviewable commits and tests;
- avoid modifying unrelated projects or repositories;
- not begin M1 or any later milestone without separate operator approval;
- not enable live trading, connect to a live account, or introduce live-order capability;
- report exact files changed, commands/tests run, results, unresolved risks, and commit SHAs;
- stop and request clarification if M0 reveals a conflict with approved specifications.

This authorization does not waive review of Arena's M0 output and does not authorize later milestones.


## B.24 Master Supervisor and interim operator-assisted mode — operator direction (2026-12-20)

The operator approved adding the Master Supervisor as a cross-cutting supervisory service above the ten agents (not Agent 11), and establishing an interim ChatGPT-assisted workflow while the application is being completed. The normative contract is in `docs/MASTER_SUPERVISOR_AND_ASSISTED_MODE.md`.

### Supervisory lifecycle
1. Freeze/hash the decision packet and point-in-time evidence before future outcomes are available.
2. Produce an advisory pre-outcome review after Agent 6 and before Agent 8. It cannot approve/reject risk or bypass mandatory safety services.
3. Append a separate post-outcome assessment after the outcome becomes observable.
4. Diagnose recurring faults with evidence, sample size, uncertainty and alternative explanations; do not infer defects from one loss.
5. Send reproducible improvement briefs to Agent 9. Agent 9 creates versioned candidates only; Agent 10 evaluates them with leakage-free walk-forward controls and sealed holdout.
6. The operator explicitly approves or declines promotion of an exact candidate hash. Preserve rollback.

### Interim operating workflow
Until the automated system is complete, MT5 desktop runs on the operator's Windows computer. The operator supplies timestamped chart/data exports or screenshots to ChatGPT; ChatGPT returns structured analysis and may recommend NO_TRADE. The operator independently verifies live quotes and broker constraints and manually places/manages demo orders. Analysis inputs, outputs, prompt/model identity where available, operator actions and eventual outcomes are journaled using the same canonical contracts. This workflow is user-triggered and does not imply direct localhost/MT5 access or continuous background monitoring.

### Revised milestone sequence
M0 repository foundation; M1 contracts/safety; M2 persistence/point-in-time data; M3 MT5 read-only bridge; M4 Agents 1–4; M5 Agents 5–6; M6 Agents 9–10; M7 Agent 8; M8 Agent 7 demo execution; M9 Master Supervisor; M10 API/dashboard; M11 Windows packaging/commissioning. This supersedes earlier M9/M10 numbering. Interim manual operation can begin without waiting for application code. M3 bridge is read-only. The supervisor is outside the order execution critical path and has no authority over active strategies, risk limits, prompts, models, registry aliases or orders.

### Authorization boundary
This is a documentation/product-scope update. It does **not** authorize implementation beyond M0. The previously recorded M0 authorization remains unchanged. M1–M11 require separate operator authorization at the relevant milestone gates. No live-trading capability is authorized; v1 remains demo-only.


## B.25 M0 implementation record — repository foundation

**Implementation branch:** `docs/master-supervisor-and-assisted-trading` (same review branch as the approved documentation update). **Scope:** M0 only. This record does not authorize M1.

### Delivered in M0
- Added `pyproject.toml` with package metadata, Python 3.11–3.13 support declaration, setuptools build configuration, and pinned development tools (pytest, Ruff and mypy).
- Added the initial `app/` package tree for core, orchestration, all ten agent namespaces, domain, services, MT5/news/LLM adapters, data, backtesting and dashboard. These are package boundaries only; no trading logic is implemented.
- Added smoke tests for package imports, metadata and demo-only environment defaults.
- Added Windows GitHub Actions CI matrix for Python 3.11, 3.12 and 3.13. It runs pytest, Ruff lint, Ruff formatting check and strict mypy.
- Corrected README navigation/status and public-repository safety wording; removed obsolete `REDIS_URL` from `.env.example`; expanded Python build/test ignores.

### Local verification performed in the available Python 3.13.5 environment
- `python -m pytest -q`: **5 passed**.
- `python -m compileall -q app tests`: exit code 0.
- `python -m pip install --no-deps --no-build-isolation -e .`: editable package build/install succeeded.
- Ruff and mypy were not installed in the local execution environment; their checks are delegated to the new Windows GitHub Actions matrix and must be confirmed from its run results before M0 is marked complete.
- No Windows target-machine test, MT5 integration, database integration, broker connection or trading test was performed or claimed.

### Authorization and next gate
M0 CI verification: GitHub Actions run 50671352113 completed successfully on Windows with Python 3.11, 3.12 and 3.13; pytest, Ruff lint, Ruff format check and strict mypy all passed. This does not replace target-machine, MT5 or database validation. M1 implementation and validation status are recorded in §B.26. v1 remains demo-only.


## B.26 Operator authorization and implementation record — M1 (2026-12-20)

The operator explicitly authorized implementation of M1 after M0 CI completed successfully.

**Authorized scope:** domain contracts and safety core only.

### M0 CI verification update
GitHub Actions run [50671352113](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/50671352113) completed with conclusion **success**. All three Windows matrix jobs (Python 3.11, 3.12 and 3.13) completed installation, pytest, Ruff lint, Ruff formatting and strict mypy successfully. This verifies the configured CI workflow for the M0 commit; it does not establish target-PC, MT5, PostgreSQL or broker integration.

### M1 delivered code
- Versioned immutable Pydantic contracts for agent envelopes, market quotes, trade decisions and risk-decision records; strict rejection of unknown fields, non-UTC timestamps, crossed quotes and inconsistent/missing protective levels.
- Shared enums for all ten agents, Master Supervisor, interim operator-assisted analyst, decision actions, timeframes, trade modes and cycle states.
- Deterministic cycle FSM with explicit permitted transitions, correlation IDs, monotonic checkpoint versions and optimistic concurrency checks.
- Checkpoint storage protocol plus a thread-safe in-memory adapter for unit tests only. **Production PostgreSQL checkpoint persistence is deliberately deferred to M2**; the in-memory adapter is not production durability.
- Demo-only safety guard requiring explicit demo mode, live trading disabled, inactive kill switch, connected terminal, positively identified DEMO account and exact configured demo login/server match.
- No MT5 package import, broker connection, order-submission method, live-trading path, database driver or production database adapter was added.

### M1 validation status
Code and automated tests have been added to the repository. Local execution and GitHub Actions validation are pending; no M1 test result is claimed.

### Authorization boundary
M1 does not authorize M2 persistence, MT5 integration, agent behavior, risk sizing/token issuance, order execution, dashboard work or live trading. M2 and later milestones remain subject to their own operator gates. v1 remains demo-only.


## B.27 Operator authorization and implementation record — M2 (2026-12-21)

The operator explicitly authorized M2 implementation on 2026-12-21.

**Delivered scope**
- SQLAlchemy 2.x engine/session setup using psycopg 3; Alembic migration environment and initial PostgreSQL schema.
- Initial relational schema covering instruments, market data, news and revisions, analytics/features, forecasts, decisions, risk, trading events, research/evaluation, operations/checkpoints/jobs/audit, and supervisory records.
- PostgreSQL checkpoint adapter implementing the M1 checkpoint storage contract with compare-and-swap updates.
- Repository interfaces and transaction-scoped Unit of Work; PostgreSQL durable job queue with idempotent enqueue and row-lock/SKIP LOCKED claim semantics.
- Append-only market/news revisions, immutable dataset snapshot manifests with SHA-256 verification, and database triggers preventing UPDATE/DELETE on selected historical/supervisory tables.
- PointInTimeDataService applies both event/publication time and availability/ingestion time filters and selects only the latest revision available at the requested UTC as-of boundary.
- Explicit data-quality findings for OHLC and availability timestamp issues; no silent repair.
- SQLite-backed unit fixtures plus a dedicated PostgreSQL 17 migration/trigger CI job.

**Validation status:** M2 implementation and test code are committed. Local execution and GitHub Actions validation are pending; no M2 pass result is claimed.

**Boundaries:** no MT5 adapter, broker connection, agent runtime, trading execution, risk-token issuance, API/dashboard or live-trading path was added. M3 was separately authorized by the operator on 2026-12-21; M4 and later remain separately gated. PostgreSQL target-PC installation, backup/restore and Windows operations remain operator validation tasks.


## B.28 Operator authorization and implementation record — M3 (2026-12-21)

The operator explicitly authorized M3 implementation on 2026-12-21.

**Delivered scope**
- Added a lazily imported, dependency-injected MetaTrader 5 read-only client. CI and non-Windows development do not require the vendor package.
- Terminal initialization fails closed unless the terminal is connected and the exact configured login/server are positively identified as a DEMO account. Account identity is rechecked before every public read.
- Added broker symbol discovery and contract metadata extraction (currencies, contract size, point/digits, tick size/value, volume limits/step, stop/freeze levels and trade mode).
- Added UTC/Decimal quote and historical-bar normalization, OHLC quality flags, quote staleness checks and bar-gap candidates.
- Added persistence helpers for broker-discovered instrument metadata and idempotent append-only market bars using M2 repositories/models.
- Added a bearer-token authenticated, loopback-only, GET-only local HTTP API for account, symbols, quotes and historical bars. Non-loopback binds are rejected; write methods return 405.
- Added mock-based adapter, account rejection, persistence, stale/gap, API authentication and HTTP method tests.
- No MT5 order submission, order modification, position management, risk token, automated trading cycle or live-account path was added.

**Validation status**
- M3 source and tests are committed. The new M3 test suite has not yet been confirmed by a completed GitHub Actions run.
- Real MetaTrader5 terminal/broker connectivity and the target Windows 11 checklist remain **NOT VALIDATED ON TARGET WINDOWS**.
- M2 rollback test failure was traced to SQLite legacy transaction mode around SAVEPOINT. The test fixture now explicitly begins SQLite transactions; the subsequent Windows run reported all unit tests passing on Python 3.11–3.13 and PostgreSQL migration/trigger checks passing. Ruff lint then failed on existing repository-wide import ordering/line-length issues; format and strict mypy remain unverified.

**Boundaries**
- M3 is read-only. Agent 7 order execution remains outside this milestone and separately gated at M8.
- M4–M11 remain separately gated. No later milestone is authorized by this record.


## B.29 M3 completion work — maximum MT5 history and operator tooling (2026-12-21)

### Additional implementation delivered
- Added `HistoryBatch` and `available_history()`, using MT5 `copy_rates_from_pos` with a bounded maximum request. The terminal's `maxbars` setting is recorded when available. Returned bars are normalized to UTC/Decimal, sorted chronologically, and duplicate open timestamps fail closed.
- Added explicit numeric validation, negative volume/spread quality flags, OHLC findings, and history limit reporting. The request cap is configurable up to 2,000,000 bars.
- Added `ingest_available_history()` to persist broker metadata and all returned bars. PostgreSQL/SQLite persistence uses bounded conflict-safe inserts; existing bars are never overwritten and duplicates are counted.
- Added a coverage report with requested/terminal limits, row counts, oldest/newest timestamps, quality-flag count, and candidate gaps.
- Added authenticated `GET /v1/history/coverage` and `GET /v1/symbol/metadata` to the loopback API.
- Added append-only quote snapshot persistence with stale/future timestamp handling; history sync stores one quote per symbol before bar ingestion.
- Added M3 migration `0002_m3_bar_fields` for MT5 tick-volume and spread fields so bar provenance is preserved.
- Added Windows operator scripts: `mt5_readonly_doctor`, `mt5_history_sync`, `mt5_history_export`, and `mt5_read_api`; added local-only configuration keys to `.env.example`.
- Added streaming, atomic CSV export from PostgreSQL with UTC timestamps, real/tick volume, spread and quality flags; existing output files are protected unless overwrite is explicitly enabled.
- Read-only observation remains available while the execution kill switch is active; the full safety guard remains mandatory for any future execution component. The MT5 read adapter exposes no order API.

### Operator workflow
- Install the MT5 Python package in the Windows venv.
- Log in manually to the configured DEMO terminal; configure exact demo login/server in local `.env`.
- Increase MT5 **Max. bars in chart** to the largest supported setting, then run the doctor and per-symbol/timeframe history sync.
- Apply PostgreSQL migrations only after a verified backup. Sync commits each symbol/timeframe separately and is safe to rerun.

### Validation status
- Automated mock tests now cover maximum-history ordering/cap detection, repeated idempotent history ingestion, kill-switch/read-only separation and history coverage API.
- Latest CI run before this update had passing full pytest and PostgreSQL migration jobs but failed repository-wide Ruff checks because pre-existing M0–M2 files contain import-order, line-length and modernization diagnostics. Those unrelated style diagnostics are tracked as legacy debt; M3 now receives focused lint/format/type gates in CI.
- Real MT5 terminal/broker history depth, terminal max-bars behavior and Windows 11/PostgreSQL target setup remain **NOT VALIDATED ON TARGET WINDOWS** until the operator runs the documented commands.
- No live account, order submission, order modification or automated trading cycle was added.


## B.30 M4 implementation hardening record — 2026-12-26

**Scope:** additional reliability work within M4 (Agents 1–4). This record does not authorize M5 or any later milestone.

### Changes delivered
- Agent 1 now completes the requested MT5 metadata/history reads for all symbol/timeframe pairs before starting database persistence. The bridge exposes separate fetch and persistence functions; the collector no longer performs later broker requests while an earlier pair's persistence transaction is open.
- Agent 3 now separates transport, XML parsing and database persistence. Only explicitly transient transport errors are retried; malformed feed payloads are isolated per source; persistence/database/programming failures propagate instead of being misreported as feed failures. Network waits remain outside savepoints.
- Agent 4 now supports an explicit `LOCAL_LLM_ENABLED=false` degraded mode. It emits a structured `abstained` assessment with unknown direction, uncertain sentiment, maximum uncertainty and no fabricated evidence; it does not require or contact a model endpoint in this mode. Invalid model schemas, fabricated evidence spans and unavailable local-model endpoints also produce explicit abstentions with machine-readable reasons instead of aborting the news-analysis batch.
- Added regression coverage for Agent 1 fetch-before-persist ordering, Agent 3 malformed-feed continuation and persistence-error propagation, and Agent 4 no-LLM, schema-invalid, evidence-invalid and provider-unavailable abstention paths.
- Updated `.env.example` with the explicit Agent 4 local-LLM enable switch.

### Validation
- GitHub Actions run [51953372603](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51953372603) completed successfully.
- Windows Python 3.11, 3.12 and 3.13: **375 passed, 6 skipped** in each matrix job; Ruff lint, Ruff format and strict mypy passed.
- PostgreSQL migration/integration job passed, including append-only schema/guard verification.
- The six skipped tests in the Windows jobs require `DATABASE_URL`; PostgreSQL-specific validation ran in its dedicated CI job.
- CI uses deterministic fixtures/mocks. Real broker terminal reads, live provider feed terms/reachability, and local-model runtime quality remain **NOT VALIDATED ON TARGET WINDOWS**.

### Remaining M4 gates
- Confirm the final operator-approved news source allowlist and applicable provider terms/rate limits before enabling real collection.
- Run the local LLM against the selected target-machine model and verify structured-output quality/latency; no model/runtime has been silently selected by this change.
- Complete target-Windows MT5 read-only and local-model commissioning. No order submission or live-trading capability was added.


## B.31 M4 cross-agent point-in-time integration test — 2026-12-26

**Scope:** strengthened the Agent 2 service-level acceptance evidence within M4; no later milestone is authorized.

### Test added
- Added an integration test that seeds 60 finalized M5 market-bar revisions, including a later-arriving correction for the newest bar.
- Agent 2 is exercised through `QuantAnalysisService.analyze_and_persist`, not by calling the indicator function directly.
- The first as-of run proves the not-yet-available correction is excluded and the original close is used.
- Repeating the exact request proves the immutable market snapshot and feature-set rows are reused (no duplicate rows).
- Advancing the as-of boundary proves the later correction becomes visible, changes the resulting feature value, and creates a distinct snapshot/feature-set identity.
- This covers the hand-off from persisted M2 market records through point-in-time retrieval, Agent 2 calculations, snapshot hashing and immutable feature persistence.

### Validation
- Commit: [36fa8c7](https://github.com/DeadBotKing/AI_Trading_System/commit/36fa8c73438e4a975a550288bc67340fa816ec3a)
- GitHub Actions run [51954220665](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51954220665) completed successfully.
- Windows Python 3.11: **376 passed, 6 skipped, 1 warning**.
- Windows Python 3.12: **376 passed, 6 skipped, 1 warning**.
- Windows Python 3.13: **376 passed, 6 skipped, 1 warning**.
- PostgreSQL migrations/integration: **6 passed**.
- Ruff lint, Ruff format and strict mypy: passed in all Windows matrix jobs.
- The six Windows skips are PostgreSQL-`DATABASE_URL` tests; those tests ran in the dedicated PostgreSQL job.

### Remaining M4 scope
- This adds a focused Agent 2 persistence/PIT integration test; it does not claim that every Agent 1–4 acceptance criterion is complete.
- Still required: audit the full M4 contract matrix and add end-to-end coverage for the complete Agent 1 ingestion → Agent 2 analysis path, Agent 3 revision ingestion → Agent 4 persisted assessment path, plus failure/restart and concurrency behavior where required.
- Operator approval of the final live news-source allowlist/terms and target-Windows MT5/local-model commissioning remain external gates.
- No live trading or order-submission capability was added; M5 remains unauthorized.

## B.32 M4 Agent 3 → Agent 4 persisted abstention integration — 2026-12-26

**Scope:** added a service-level integration test for the no-local-model operating mode, remaining within M4.

### Test added
- Ingests a timestamped RSS article through Agent 3's persistence path.
- Runs Agent 4 with the explicit `LOCAL_LLM_ENABLED=false` configuration and no endpoint/model settings.
- Verifies that Agent 4 persists a structured abstention (`llm_disabled`, unknown direction, uncertain sentiment, maximum uncertainty, empty evidence spans).
- Repeats the same as-of analysis and verifies the persisted assessment is reused without creating a duplicate row.
- This validates the Agent 3 persisted revision → Agent 4 point-in-time selection → explicit degraded analysis → assessment persistence/cache hand-off.

### Validation
- Implementation commit: [8037ad9](https://github.com/DeadBotKing/AI_Trading_System/commit/8037ad9074b29f4377175b8d0f89889cf727ab88).
- The first CI attempt identified a Ruff formatting-only issue in the new test; the missing top-level blank line was corrected in [9703a99](https://github.com/DeadBotKing/AI_Trading_System/commit/9703a99f94298d6908958b7cde6fb44d45599ab9).
- Final GitHub Actions run [51954852993](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51954852993) completed successfully.
- Windows Python 3.11, 3.12 and 3.13: all quality jobs passed; PostgreSQL migration/integration job passed.
- Final CI test totals and static-analysis results are recorded in the run logs; no target-Windows broker or local-model commissioning is implied by these mock/SQLite tests.

### Remaining M4 scope
- The new test closes the explicit no-LLM persistence/cache path, not the full M4 milestone.
- Remaining work is the complete Agent 1 → Agent 2 service integration, Agent 3 → Agent 4 normal model-output integration under persisted revisions, and targeted failure/concurrency/restart acceptance coverage.
- The final operator-approved source allowlist/terms and target-machine MT5/local-model commissioning remain open.
- No M5 or later milestone is authorized by this record.

## B.33 M4 Agent 1 → Agent 2 end-to-end integration — 2026-12-26

**Scope:** added a deterministic end-to-end hand-off test from the read-only market-data collector through Agent 2's point-in-time analysis and immutable feature persistence.

### Test added
- Uses a fixture implementing only the MT5 read methods required by Agent 1; no order/execution interface exists.
- Agent 1 receives broker symbol metadata and 60 closed M5 bars, then persists the instrument metadata and market records through the production bridge persistence functions.
- Agent 2 then reads those persisted rows through its point-in-time service, calculates the quantitative feature set and persists its source snapshot and feature-set record.
- Assertions verify all 60 bars were ingested, broker metadata exists, Agent 2 sees the expected 60-bar sample and last close, and exactly one immutable snapshot/feature-set pair is created.
- Together with B.31, this covers both the complete ingestion-to-analysis path and the late-arriving revision/as-of replay behavior.

### Validation
- Implementation commit: [4f409d7](https://github.com/DeadBotKing/AI_Trading_System/commit/4f409d7c2e02c6a590f707bf2846899037339373).
- The first CI attempt found a formatting-only blank-line issue in the new test; it was corrected in [637b2c5](https://github.com/DeadBotKing/AI_Trading_System/commit/637b2c552f24db80f784a0e3625ad5fe16e81d34).
- Final GitHub Actions run [51955530858](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51955530858) completed successfully.
- Windows Python 3.11: **378 passed, 6 skipped, 1 warning**.
- Windows Python 3.12: **378 passed, 6 skipped, 1 warning**.
- Windows Python 3.13: **378 passed, 6 skipped, 1 warning**.
- PostgreSQL migrations/integration: **6 passed**.
- Ruff lint, Ruff format and strict mypy passed in all Windows matrix jobs.

### Remaining M4 scope
- This closes the deterministic Agent 1 → Agent 2 market-data service hand-off in CI; the real MT5 terminal and broker remain target-Windows commissioning tasks.
- The Agent 3 → Agent 4 no-LLM abstention/cache path is covered by B.32. Normal local-model output persistence, malformed-feed/provider failure recovery and concurrency/restart behavior still require a complete acceptance audit.
- Operator-approved live news-source terms/allowlist and target-machine local-model commissioning remain open.
- No M5 or later milestone is authorized by this record.
## B.34 M4 Agent 3 → Agent 4 local-model persistence lifecycle — 2026-12-26

**Scope:** verified the normal local-model path through the real OpenAI-compatible adapter, Agent 4 validation, persisted assessment, cache reuse and source-metadata invalidation. The HTTP boundary is mocked in CI; no target-machine model is claimed to have been commissioned.

### Test added
- Ingests a timestamped RSS item through Agent 3 and persists its article revision.
- Constructs Agent 4 using the environment-backed factory with an explicit loopback endpoint and model identifier.
- Exercises the production OpenAI-compatible adapter request shape (chat completions, JSON-object response format, deterministic temperature) using a deterministic local HTTP fixture.
- Validates the returned model payload against Agent 4's schema and exact article evidence.
- Verifies persistence of an analyzed assessment with the pinned model version.
- Verifies that an identical repeat reuses the assessment without a second model call.
- Changes the persisted source trust metadata and verifies the metadata hash invalidates the old cache entry, invokes analysis again, and appends a second assessment carrying the updated trust basis.
- Verifies model-generated source reliability is not accepted as calibrated evidence: persisted value remains the conservative uncalibrated default.

### Validation and correction history
- Initial implementation commit: [a13d49c](https://github.com/DeadBotKing/AI_Trading_System/commit/a13d49c511793a3f6e02fe401b8f94844875e394).
- First CI exposed a test-fixture NameError; replaced the local response class with a deterministic context-manager mock.
- The next CI run exposed a formatting-only issue; applied the exact Ruff spacing/line-wrap correction.
- Final commit: [fe956e3](https://github.com/DeadBotKing/AI_Trading_System/commit/fe956e3ddefa1516addebc3e8899023e9e517f5a).
- Final GitHub Actions run [51961331134](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51961331134) completed successfully.
- Windows Python 3.11: **379 passed, 6 skipped, 1 warning**.
- Windows Python 3.12: **379 passed, 6 skipped, 1 warning**.
- Windows Python 3.13: **379 passed, 6 skipped, 1 warning**.
- PostgreSQL migrations/integration: **6 passed**.
- Ruff lint, Ruff format and strict mypy passed in all Windows matrix jobs.

### Remaining M4 scope
- This validates the normal Agent 3 → Agent 4 model-backed persistence lifecycle with a mocked local endpoint. It does not validate the actual model's analytical quality, latency, context limits or Windows runtime.
- The next code-level focus is failure/restart/concurrency behavior for news collection and assessment persistence, plus a final contract audit across Agents 1–4.
- The operator-approved news-source allowlist/terms and target-machine MT5/local-model commissioning remain open.
- No M5 or later milestone is authorized by this record.
## B.35 M4 Agent 4 concurrent assessment serialization — 2026-12-26

**Scope:** hardens Agent 4's persisted assessment path against concurrent workers processing the same immutable article revision.

### Implementation
- Before checking the assessment cache or invoking the local model, Agent 4 now locks the selected NewsArticleRevision row with SQLAlchemy SELECT FOR UPDATE.
- On PostgreSQL's normal READ COMMITTED isolation, a second worker targeting the same revision waits for the first transaction; after the lock is released it performs the cache lookup and can reuse the committed assessment instead of racing to create a duplicate model request.
- The locked row's content reference is revalidated before JSON decoding; missing/empty content remains fail-closed.
- Added a service integration assertion that observes the FOR UPDATE clause on the executed ORM statement. SQLite CI verifies the code path/statement construction; it does not emulate PostgreSQL row-lock concurrency.

### Validation
- Implementation commits: [951132e](https://github.com/DeadBotKing/AI_Trading_System/commit/951132eab9fba5642c6cb6c136d5c53d31dc3069), [98e15e5](https://github.com/DeadBotKing/AI_Trading_System/commit/98e15e5a835ad7ade40dac08e83446300bd21376), [f4da0e0](https://github.com/DeadBotKing/AI_Trading_System/commit/f4da0e0154b1d66f0c4aee08149bad2174727890), [144ba1a](https://github.com/DeadBotKing/AI_Trading_System/commit/144ba1a57bda12e549ac0ed9a1e8144ed01200f9), and final [66755f4](https://github.com/DeadBotKing/AI_Trading_System/commit/66755f4054c00e25a63536fb29fa7bc6a8916424).
- Intermediate CI runs exposed a misplaced test assertion and a mypy narrowing issue after row locking; both were corrected before final validation.
- Final GitHub Actions run [51962243384](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51962243384) completed successfully.
- Windows Python 3.11: **379 passed, 6 skipped, 1 warning**.
- Windows Python 3.12: **379 passed, 6 skipped, 1 warning**.
- Windows Python 3.13: **379 passed, 6 skipped, 1 warning**.
- PostgreSQL migrations/integration: **6 passed**.
- Ruff lint, Ruff format and strict mypy passed in all Windows matrix jobs.

### Remaining concurrency validation
- A dedicated two-connection PostgreSQL contention test has now been added (see B.36); it holds the first model call open, starts a second worker, observes the second FOR UPDATE statement waiting, then verifies one provider call and one persisted assessment.
- This locking change is not a substitute for an assessment uniqueness/idempotency policy if deployments use stronger snapshot isolation or multiple database backends.
- No target-machine model quality or latency claim is made; no M5+ work is authorized.
## B.36 M4 PostgreSQL concurrent Agent 4 integration — 2026-12-26

**Scope:** added a real PostgreSQL two-worker contention test for the Agent 4 revision lock.

### Test design and assertions
- Creates an isolated news source and article revision in PostgreSQL using unique test identities.
- Starts worker 1 in its own SQLAlchemy session. Its provider blocks after the revision row lock has been acquired.
- Starts worker 2 in a separate session and observes its SELECT FOR UPDATE statement reaching the database while worker 1 still holds the lock.
- Releases worker 1, allowing it to persist and commit the assessment; worker 2 then acquires the lock and must find/reuse that committed assessment.
- Asserts worker 1 reports a newly created assessment, worker 2 reports cache reuse, the provider was called exactly once, and exactly one NewsAssessment row exists for the revision.
- Uses independent connections and a bounded thread pool; test events have timeouts and the first provider call is released in a finally block to avoid a stranded worker on assertion failure.

### Validation
- Test commit: [eccadba](https://github.com/DeadBotKing/AI_Trading_System/commit/eccadbab1dc8ace74863b9d83c864c93ced33d96), with import/format corrections in [9c0d2c1](https://github.com/DeadBotKing/AI_Trading_System/commit/9c0d2c1552f4aa2f76236470f74acce1a548c4be), [6615119](https://github.com/DeadBotKing/AI_Trading_System/commit/6615119f906e968c2a8865f807721348c4d65f44), and final [05d8c4c](https://github.com/DeadBotKing/AI_Trading_System/commit/05d8c4c2a03187125eee2b1550fa7e10bf00a743).
- Final GitHub Actions run [51963050633](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51963050633) completed successfully.
- PostgreSQL migrations/integration: **7 passed**, including the new two-connection contention test.
- Windows Python 3.11, 3.12 and 3.13: **379 passed, 7 skipped, 1 warning** in each matrix job.
- Ruff lint, Ruff format and strict mypy passed in all Windows matrix jobs.

### Remaining limitation
- The test establishes the behavior on the repository's PostgreSQL CI service at READ COMMITTED; deployments using stronger isolation levels or another database backend need their own concurrency policy/verification.
- The test uses a deterministic provider fixture. Actual local-model analytical quality, latency and Windows runtime remain target-machine commissioning items.

## B.37 M4 Agent 3 transient retry and restart idempotency — 2026-12-26

**Scope:** adds regression coverage for transient upstream recovery and process-restart behavior in the Agent 3 batch runner. This remains within M4.

### Tests added
- A transient transport failure is retried once under an explicitly bounded retry policy; the next attempt succeeds and exactly one article revision is persisted.
- A simulated restart creates a fresh SQLAlchemy Session and reruns the same feed after the first batch has committed. The second run reports the article as unchanged and does not create a duplicate revision.
- Existing fault-isolation tests continue to verify that non-transient invalid payloads are not retried, malformed feeds do not stop later sources, and persistence failures propagate rather than being classified as feed errors.

### Validation
- Implementation commit: [835690f](https://github.com/DeadBotKing/AI_Trading_System/commit/835690f851f0f2b3293895207bfd9e79e22d61a7).
- GitHub Actions run: [51966834011](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51966834011) — successful.
- Windows Python 3.11: 381 passed, 7 skipped, 1 warning.
- Windows Python 3.12: 381 passed, 7 skipped, 1 warning.
- Windows Python 3.13: 381 passed, 7 skipped, 1 warning.
- PostgreSQL migration/integration job: 7 passed.
- Ruff lint, Ruff format, dashboard JavaScript syntax validation and strict mypy: successful.

### Remaining M4 scope
- This closes the tested transient-retry and committed-batch restart paths, not all Agent 3 operational failure modes. A process crash before the caller commits still relies on the caller's transaction rollback; no durable scheduler/lease mechanism is claimed.
- The full Agent 1–4 acceptance matrix still needs final reconciliation against every contract and documented failure mode.
- Operator-approved live news-source allowlist/terms and target-Windows MT5/local-model commissioning remain external gates.
- No M5 or later milestone is authorized.

## B.38 M4 Agent 3 retry-exhaustion source isolation — 2026-12-26

**Scope:** verifies that a feed which remains unavailable after all configured transient retries does not prevent subsequent healthy feeds from being collected.

### Test added
- The first configured source raises a transient transport error on all three permitted attempts.
- The runner records one source failure after retry exhaustion, proceeds to the next source, and persists the healthy source's article.
- Assertions verify the exact attempt counts (3 for the unavailable source, 1 for the healthy source), batch totals, failure attribution and absence of partial data from the failed source.

### Validation
- Implementation commit: [bb468e0](https://github.com/DeadBotKing/AI_Trading_System/commit/bb468e00f65f7f087aa81ba89ec22d07a3493d38).
- GitHub Actions run: [51967230875](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51967230875) — successful.
- Windows Python 3.11, 3.12 and 3.13: 382 passed, 7 skipped, 1 warning on each version.
- PostgreSQL migration/integration job: 7 passed.
- Ruff lint, Ruff format, dashboard JavaScript syntax validation and strict mypy: successful.

### Remaining M4 scope
- Agent 3's retry, malformed-feed isolation, persistence-failure propagation, idempotency and committed-batch restart paths now have explicit regression coverage. A crash before the caller commits still relies on transaction rollback; no durable scheduler/lease mechanism is claimed.
- The complete Agent 1–4 acceptance matrix and target-environment gates remain open.
- No M5 or later milestone is authorized.

## B.39 M4 transaction-boundary, news-integrity and recovery hardening — 2026-12-26

**Scope:** closes several concrete failure modes found during the final Agent 1–4 audit. This remains M4; it does not authorize M5 or any later milestone.

### Agent 1 — MT5 batch transaction boundary
- `MarketDataCollector.collect` now rejects a SQLAlchemy Session that already has an active transaction before making any broker request. This prevents caller-owned prior database work from remaining open during MT5 network latency.
- The collector still fetches every requested symbol/timeframe pair before the first database write. A later fetch failure therefore leaves the batch unpersisted.
- Added regression coverage for pre-existing transaction rejection and fetch failure before any partial persistence.

### Agent 3 — RSS batch transaction boundary
- `NewsCollectorRunner.collect_all` now fetches and parses every enabled feed into an in-memory batch before opening the first persistence savepoint; each individual response remains capped by the configured max_bytes limit. Later feeds can no longer be fetched while an earlier feed's database transaction is open.
- The runner rejects a Session with an already-active transaction before any network request.
- Existing per-source transient retry, malformed-feed isolation and persistence-error propagation remain intact. Persistence still occurs in per-source savepoints after the complete network/parse phase; the caller owns the outer commit/rollback.
- Added tests asserting exact order (`fetch all feeds` before `persist any feed`), no active transaction during each fetch, and fail-fast behavior when the caller supplies an active transaction.

### Agent 3 — Concurrent distinct article revisions
- A uniqueness collision on `(article_key, revision_no)` is no longer automatically counted as `unchanged`.
- After a duplicate conflict, persistence reloads the winning latest revision. Identical content is counted as unchanged; distinct content is retried at the next revision number with a bounded retry budget.
- Out-of-order concurrent revisions fail closed instead of creating a revision sequence whose ingestion timestamps would violate point-in-time ordering.
- Added a deterministic competing-writer regression test proving that a distinct correction is preserved as the next append-only revision rather than silently discarded.

### Agent 4 — Persisted article content integrity and rollback recovery
- Before invoking the model, Agent 4 recomputes SHA-256 over the stored title and normalized summary and compares it with the immutable article revision's `content_hash`. A mismatch raises a persistence-integrity error and is never sent to the model.
- Added a tampered-content regression test verifying no assessment is persisted on mismatch.
- Added a rollback/restart lifecycle test: a provider result flushed but rolled back is not treated as a cache hit by a fresh Session; the new worker re-runs and commits it; a subsequent restart reuses the committed assessment.
- Updated the PostgreSQL Agent 4 concurrency fixture to use a content hash that matches its persisted article text, preserving the integrity contract in the real two-worker test.

### Validation
- Final implementation commit: [d3fb1fb](https://github.com/DeadBotKing/AI_Trading_System/commit/d3fb1fbe80d88071d5d5b27cd7403b5ae4203918).
- GitHub Actions run: [51985664787](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51985664787) — successful.
- Windows Python 3.11: **389 passed, 7 skipped, 1 warning**.
- Windows Python 3.12: **389 passed, 7 skipped, 1 warning**.
- Windows Python 3.13: **389 passed, 7 skipped, 1 warning**.
- PostgreSQL migration/integration job: **7 passed**, including the two-worker Agent 4 row-lock contention test.
- Ruff lint, Ruff format, strict mypy and dashboard JavaScript syntax validation: successful on all Windows matrix jobs.

### Remaining M4 scope
- The target Windows MT5 terminal/broker read-only commissioning remains operator-run and NOT VALIDATED by GitHub CI.
- The selected local model's real analytical quality, latency, context limits and target-Windows runtime remain NOT VALIDATED; CI exercises the adapter through deterministic HTTP fixtures only.
- Final operator approval of the live RSS source allowlist and applicable provider terms/rate limits remains required before enabling real collection.
- The full Agent 1–4 acceptance matrix still needs final reconciliation against the complete specification. This record does not declare M4 complete.
- No M5 or later milestone is authorized.

## B.40 Agent 3 PostgreSQL concurrent-revision contention validation — 2026-12-26

**Scope:** verifies the Agent 3 duplicate-revision recovery path against real PostgreSQL concurrency, not only a deterministic SQLite collision simulation.

### Test added
- Seeds an existing article revision, then starts two independent PostgreSQL Sessions in separate worker threads with different corrections for the same article key.
- A synchronization barrier ensures both workers read the same latest revision before either attempts to append the next revision.
- The unique `(article_key, revision_no)` collision is exercised against PostgreSQL. The losing worker reloads the committed winner and appends its distinct correction at the following revision number.
- Assertions verify both workers report a newly inserted correction, the final revision sequence is `[1, 2, 3]`, and both distinct correction hashes are present. No correction is silently counted as unchanged.
- The test uses bounded barrier/future timeouts and unique source/article keys so a failed contention path cannot hang the PostgreSQL CI job.

### Validation
- Implementation/test commit: [8ad6dd6](https://github.com/DeadBotKing/AI_Trading_System/commit/8ad6dd67d1844fe12ea248ccb1bc9677b3571064).
- GitHub Actions run: [51986284292](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51986284292) — successful.
- Windows Python 3.11, 3.12 and 3.13: **389 passed, 8 skipped, 1 warning** on each version.
- PostgreSQL migration/integration job: **8 passed**, including both Agent 4 single-model-call serialization and Agent 3 distinct-revision contention tests.
- Ruff lint, Ruff format, strict mypy and dashboard JavaScript syntax validation: successful on all Windows matrix jobs.

### Remaining M4 scope
- This closes the tested concurrent revision-collision path; it does not add a durable feed scheduler, lease system or automatic retry of a failed outer database transaction.
- The target-environment commissioning and full Agent 1–4 acceptance reconciliation listed in B.39 remain open.
- No M5 or later milestone is authorized.

## B.41 Agent 2 feature-persistence rollback and restart recovery — 2026-12-26

**Scope:** adds an explicit lifecycle regression test for Agent 2's immutable snapshot and feature-set persistence when the caller rolls back the outer transaction, then retries from a fresh Session.

### Test added
- Seeds a fixed, point-in-time market-bar set and starts a physical outer SQLite transaction before the nested savepoint path. This explicit SQL BEGIN is required because SQLite's legacy transaction mode does not start a database transaction for a preceding SELECT; without it, releasing the first SAVEPOINT can commit independently of SQLAlchemy's logical Session transaction.
- Calls analyze_and_persist, verifies the snapshot and feature rows are visible inside the uncommitted transaction, and rolls the transaction back.
- A fresh Session verifies that neither persisted row survived the rollback, then retries and commits the same analysis.
- A subsequent fresh Session verifies idempotent reuse of the committed snapshot and feature set, with exactly one row of each.

### Validation
- Test commit: [5161546](https://github.com/DeadBotKing/AI_Trading_System/commit/5161546ae17ca2649c7fbabde6c6f69ec54b5855).
- GitHub Actions run: [51987491620](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/51987491620) — successful.
- Windows Python 3.11: **390 passed, 8 skipped, 1 warning**.
- Windows Python 3.12: **390 passed, 8 skipped, 1 warning**.
- Windows Python 3.13: **390 passed, 8 skipped, 1 warning**.
- PostgreSQL migration/integration job: **8 passed**.
- Ruff lint, Ruff format, strict mypy and dashboard JavaScript syntax validation: successful.

### Remaining M4 scope
- This verifies the Agent 2 rollback/restart lifecycle under an explicit outer transaction; it does not replace a PostgreSQL-specific concurrent Agent 2 feature-persistence test.
- The complete Agent 1–4 acceptance matrix, target-Windows MT5/local-model commissioning, and operator approval of the RSS source allowlist/terms remain open.
- No M5 or later milestone is authorized.


## B.42 Agent 2 PostgreSQL concurrent persistence convergence — 2026-12-26

**Scope:** adds a PostgreSQL-only integration test using two independent SQLAlchemy Sessions and worker threads against the same 60 closed, point-in-time bars.

### Test behavior
- Seeds an isolated instrument and 60 closed M5 bars.
- Synchronizes both workers immediately before immutable snapshot creation so neither can rely on a pre-existing snapshot lookup.
- Runs Agent 2 `analyze_and_persist` in independent transactions.
- Requires both workers to converge on identical snapshot and feature-set identifiers and the same 60-bar sample.
- Verifies exactly one matching snapshot and one feature set exist, the snapshot hash verifies, and the feature set references that snapshot.
- Uses bounded barrier/future waits and a unique per-run instrument to avoid cross-run fixture collisions.

### Validation status
- Added to the PostgreSQL-only integration suite; it is expected to run in the dedicated PostgreSQL CI job, not the Windows SQLite matrix.
- CI result is pending until the workflow for this commit completes. This test does not constitute target-Windows MT5 commissioning or validate live broker data.
- M4 remains open; no later milestone is authorized.

## B.43 Agent 2 deterministic PostgreSQL uniqueness-race coverage — 2026-12-26

**Scope:** strengthens B.42 so the PostgreSQL integration test deterministically exercises both unique-identity recovery paths in Agent 2, rather than merely starting workers near the same time.

### Test behavior
- Phase 1 synchronizes two independent Sessions after each has queried the same absent `DatasetSnapshot.snapshot_key`. Both therefore attempt the same immutable snapshot identity; the PostgreSQL unique constraint selects one writer and the other must reload and verify the committed winner.
- Phase 2 preserves every append-only row and prepares a second immutable Snapshot at a later as-of boundary. Both Sessions query the absent FeatureSet identity for that already-committed Snapshot before either inserts; both then race to persist the same feature identity, and the losing worker must recover the committed row and return the same identifier.
- Both phases use per-Session one-shot synchronization flags, bounded barriers/future waits, separate transactions, and a unique per-run instrument. The feature phase begins only after its second snapshot is committed, avoiding a test-induced lock-order deadlock. No append-only snapshot or feature row is deleted or mutated.
- Final assertions require identical results from both workers, a valid immutable snapshot hash, exactly one resulting feature row, and the feature row's `source_snapshot_id` to match the snapshot.

### Validation status
- Test and formatting corrections are committed on the M4 branch; GitHub Actions run [52005022859](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52005022859) is pending at the time of this record.
- The preceding run [52004585230](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52004585230) passed unit tests and PostgreSQL integration but failed the Ruff formatting gate because of an extra trailing blank line in `tests/test_postgres_migrations.py`. That file ending has been normalized; the new run must confirm the complete matrix.
- This is database concurrency coverage only; it does not replace target-Windows MT5 commissioning, local-model runtime/quality validation, or final Agent 1–4 acceptance reconciliation.
- M4 remains open; no M5 or later milestone is authorized.

## B.44 Agent 4 cache-integrity and transient-model recovery hardening — 2026-12-26

**Scope:** closes two cache-lifecycle defects found during the Agent 4 persistence audit. This remains M4.

### Integrity-before-cache invariant
- Agent 4 now parses the persisted article payload and recomputes SHA-256 over the stored title and summary before it looks up or reuses any `NewsAssessment`.
- A content reference modified after an earlier successful assessment therefore fails closed even when a matching assessment already exists. Cache reuse can no longer conceal post-assessment tampering.

### Transient abstention retry policy
- Successfully analyzed assessments remain reusable when the source-metadata hash matches.
- An intentional `llm_disabled` abstention remains reusable because inference is explicitly disabled by configuration.
- `local_model_unavailable`, invalid-model-output and evidence-validation abstentions are retained as audit records but are not treated as durable cache hits. A later run can retry inference after a transient outage or model-output failure.
- Once a subsequent attempt succeeds, later runs reuse the latest valid analyzed assessment instead of repeatedly calling the provider.

### Regression coverage
- Added a test that first creates a valid assessment, tampers with the persisted article content, and proves the next call rejects the content before returning a cache hit or calling the model again.
- Added a recovery test in which the provider fails once with `LocalModelError`, succeeds on the next attempt, and is called no further times after the successful assessment is committed.
- B.43 separately covers deterministic PostgreSQL uniqueness contention for Agent 2 snapshot and feature-set creation.

### Validation status
- Code and regression tests are committed on the active M4 branch. GitHub Actions validation for the latest branch head is pending; no test result is claimed for these new changes until that run completes.
- This hardening does not close target-Windows local-model commissioning, MT5 read-only commissioning, source allowlist approval, or the complete Agent 1–4 acceptance reconciliation.
- M4 remains open; no M5 or later milestone is authorized.


## B.45 PostgreSQL concurrency-test synchronization scope — 2026-12-27

**Scope:** corrects a test-harness synchronization defect exposed by the latest PostgreSQL CI run; production persistence behavior is unchanged.

### Root cause and correction
- The Agent 2 test's Session.scalar monkeypatch used a two-worker barrier for the initial snapshot-identity lookup.
- That monkeypatch remained active while the test prepared its second immutable snapshot in a single Session. The preparation lookup therefore waited for a nonexistent second worker and raised BrokenBarrierError.
- The snapshot synchronization patch is now removed immediately after the first two-worker race completes, before single-worker snapshot preparation. The feature-set barrier is installed separately only for the subsequent two-worker feature race.
- Append-only rows remain untouched; neither the assertions nor the uniqueness-race coverage are weakened.
- The formatting-only Ruff correction in tests/test_agents_m4.py is included in the same validation batch.

### Validation status
- Previous run [52005397495](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52005397495) passed 392 unit tests on Python 3.11, 3.12 and 3.13, but failed Ruff formatting and the PostgreSQL Agent 2 concurrency test because the snapshot barrier remained active during single-worker setup.
- The synchronization scope and formatting have been corrected on the active M4 branch. A new complete CI run is required; no passing result is claimed until it finishes.
- M4 remains open; no M5 or later milestone is authorized.


## B.46 Agent 3 normalized-content hash consistency — 2026-12-27

**Scope:** closes a data-integrity mismatch between RSS normalization/persistence and Agent 4's mandatory stored-content verification.

### Root cause
- Agent 3 previously calculated `content_hash` from the raw RSS summary, then normalized whitespace before returning and persisting the article.
- Agent 4 correctly recalculates the hash from the persisted title and summary. For feeds with repeated spaces, tabs or line breaks, the persisted bytes therefore differed from the original hash and Agent 4 rejected an otherwise valid article.

### Correction and regression coverage
- Normalize the summary once, calculate the content hash from that normalized value, and persist the exact same value.
- Add a regression test with leading/trailing whitespace, repeated spaces and a line break; assert the hash matches the normalized title/summary pair.
- This preserves Agent 4's fail-closed integrity check; it does not weaken validation or rewrite historical article revisions.

### Validation status
- Code, regression test and this record are committed together on the active M4 branch.
- GitHub Actions must complete against the new commit before this change is considered validated. M4 remains open; no M5 or later milestone is authorized.


## B.47 Agent 3 article-link whitespace normalization — 2026-12-27

**Scope:** makes RSS/Atom article-link parsing tolerant of harmless formatting whitespace while retaining strict HTTPS validation.

### Correction and regression coverage
- RSS link text and Atom `href` attributes are now stripped before URL validation and persistence; an empty value remains `None`.
- Added a regression test with line breaks and surrounding spaces around an otherwise valid HTTPS article URL.
- Scheme and absolute-host checks remain unchanged. No article URL is fetched by the collector.

### Validation status
- The change and regression test are committed on the active M4 branch. Full CI validation remains pending; no passing result is claimed until the latest workflow completes.
- M4 remains open; no M5 or later milestone is authorized.

## B.48 Agent 3 content-hash formatting and CI revalidation — 2026-12-27

**Scope:** records the formatting-only correction following the Agent 3 normalized-summary hash fix. No runtime behavior or test assertions were weakened.

### CI evidence and correction
- Workflow run [52065147769](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52065147769) executed against commit `7e1d3765bb8101eb0bc4b4c7c0ed1f5a951b7159`.
- Windows Python 3.11, 3.12 and 3.13 each completed the unit suite with **394 passed, 9 skipped, 1 warning**.
- Ruff lint and dashboard JavaScript syntax validation passed on all three Windows jobs.
- PostgreSQL migrations and append-only/integration checks passed: **9 passed**.
- Ruff format identified two layout-only differences in `app/agents/agent_03_news_collector/rss.py` and `tests/test_agents_m4.py`. Strict mypy was skipped because the format gate failed first.
- Both lines were reformatted without changing the hash algorithm or regression expectations in commit [7b67eb3](https://github.com/DeadBotKing/AI_Trading_System/commit/7b67eb3978a3f874fdc0d53e3c3c08ef4ae3bb5a).

### Validation status
- A complete CI run against the formatting correction is still required. Do not treat M4 as validated from run 52065147769 because its quality jobs failed at Ruff format.
- Target-Windows MT5 commissioning, local-model runtime/quality validation, RSS source/terms approval and final Agent 1–4 acceptance reconciliation remain open.


## B.49 M4 cross-agent acceptance and versioned news contract — 2026-12-27

**Scope:** close the code-level acceptance gap for persisted Agent 01 → 02 and Agent 03 → 04 handoffs, including revision-aware point-in-time behavior, transient model recovery and schema compatibility.

### Implementation
- Added deterministic cross-agent acceptance coverage for the Agent 03 collector → persisted article revision → Agent 04 analysis/cache path.
- Added restart/recovery coverage: a transient local-model outage creates an auditable abstention; a new session retries the same immutable revision after recovery; a later run reuses only the successful assessment.
- Added point-in-time correction coverage: an as-of query before a correction continues to see the earlier article revision even after the correction is ingested; a later as-of query sees and analyzes the corrected revision.
- Added the strict Pydantic `NewsArticleContent` v1 contract with schema version, article identity, revision number, title, summary, provider and source kind. Agent 03 serializes this contract; Agent 04 validates schema and revision identity before checking the content hash or looking up cached assessments.
- Preserved backward compatibility for legacy payloads that predate explicit schema/identity fields by treating missing optional metadata as legacy v1. Unsupported schema versions, mismatched article keys and mismatched revision numbers fail closed.
- Added schema version v1 to persisted `NewsIntelligence` outputs. Existing model-version and source-metadata cache boundaries remain intact.

### Automated evidence
- `tests/test_agents_m4.py`: successful Agent 03 → 04 lifecycle and cache reuse; transient model outage/restart recovery; point-in-time article correction; versioned payload persistence; unsupported-version/identity rejection; legacy-v1 compatibility.
- Existing Agent 01 → 02 persisted market-data and point-in-time analysis integration coverage remains in the same suite.
- CI run [52074157753](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52074157753), commit `9ac13738496f086634345a308baa496bdfddaf2d`: **402 passed, 9 skipped** on each of Windows Python 3.11, 3.12 and 3.13; Ruff lint/format, strict mypy and dashboard JavaScript checks passed; PostgreSQL migration/integration job passed.

### Remaining M4 limitations
- This closes code-level handoff/revision/schema checks only. It does not certify local-model analytical quality/latency on the deployment laptop, live MT5 terminal behavior, news-provider terms/allowlist approval, or the complete M4 acceptance matrix.
- M4 remains open until the remaining Agent 01–04 audit items and target-environment/operator acceptance are reconciled. No M5 or later milestone is authorized by this record.


## B.50 Agent 01 MT5 history-boundary validation — 2026-12-27

**Scope:** harden the contract between the read-only MT5 adapter, Agent 01 and the persistence bridge before any market-data writes.

### Implementation
- Added `_validate_history_batch` in `app/services/mt5_data_bridge.py`.
- Validate exact broker metadata symbol, history-batch instrument/timeframe, request limit, terminal limit, bar count, each bar's instrument/timeframe, UTC-aware event/availability timestamps, event-before-availability ordering, and strictly increasing unique bar open times.
- Invoke the same validation after broker fetch and again at the public persistence boundary, so direct callers cannot bypass the checks.
- Validation occurs before `persist_symbol_metadata` or `persist_bars`; malformed batches cannot create partial instrument/market rows.
- Updated the Agent 01 fetch-failure fixture to use the typed `BrokerSymbolMetadata`/`HistoryBatch` contract rather than arbitrary objects.

### Automated evidence
- New tests in `tests/test_mt5_read_only.py`: broker metadata symbol mismatch, batch envelope identity mismatch, and bar identity mismatch with zero DB writes.
- Existing tests cover closed-candle exclusion, terminal/request limits, duplicate timestamps, non-finite prices, OHLC quality flags, stale/future quotes, append-only closed-bar revisions, fetch-all-before-persist, broker I/O prohibition inside active DB transactions, and no partial persistence on fetch failure.
- CI run [52075033569](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52075033569), commit `a648cb00963e65111fae0ac7d5fd6a6ef91f6977`: **405 passed, 9 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration job passed.

### Remaining Agent 01 gaps
- Broker symbol contract specifications are still stored as a mutable current snapshot. The existing `Instrument.effective_to_utc` is not used by `persist_symbol_metadata`; historical contract-spec revisions need a separate design/migration before they can be used as point-in-time backtest inputs.
- Real Alpari terminal behavior, actual broker timezone/DST semantics, all requested symbol/timeframe availability, terminal Max bars setting and any need for deeper paging must be commissioned on the target Windows PC.
- Terminal reconnect/shutdown failure handling, out-of-order fault injection and collection-run observability remain open.


## B.51 Point-in-time broker contract specification history — 2026-12-27

**Scope:** preserve broker-discovered symbol contract specifications as immutable, time-addressable observations rather than relying only on the mutable current `Instrument.contract_spec` snapshot.

### Implementation
- Added `InstrumentContractRevision` with instrument FK, revision number, broker symbol, base/quote currency, canonical contract-spec JSON, SHA-256, observation time, record time and source.
- Added Alembic Migration `0008_instrument_contract_history`, including PostgreSQL append-only UPDATE/DELETE trigger and point-in-time index.
- Existing instrument rows are backfilled as a `migration_snapshot` at migration time. The migration deliberately does not claim that the current contract spec was valid at the legacy `Instrument.effective_from_utc`; historical changes before migration cannot be reconstructed. Legacy backfill rows have a null stored SHA-256; the runtime can recompute their canonical hash for idempotency checks.
- Updated `persist_symbol_metadata` to require UTC-aware observation time, append only when the canonical metadata hash changes, reject changed metadata with non-monotonic observation time, and retain the current `Instrument` row as a compatibility snapshot.
- Added `get_instrument_contract_as_of` to retrieve the latest specification observed at or before a UTC boundary.

### Automated evidence
- SQLite tests verify no duplicate revision for repeated metadata, append of a changed contract, preservation of the old revision, as-of retrieval and rejection of naive timestamps.
- PostgreSQL integration verifies Migration 0008, the new table/columns, and the append-only trigger rejecting UPDATE/DELETE.
- CI run [52076077031](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076077031), commit `4647d7fa21503861ba221eeb3e21e1cd983cf795`: **407 passed, 10 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration passed.

### Remaining limitations
- Contract observations begin at the migration snapshot for pre-existing instruments; no pre-migration contract history is inferred.
- The current `Instrument.contract_spec` remains mutable for compatibility; point-in-time consumers must use `InstrumentContractRevision` / `get_instrument_contract_as_of`.
- Actual broker metadata and observation cadence still require commissioning against the user's Alpari terminal. This does not close target MT5 validation or the full Agent 01 acceptance matrix.


## B.52 MT5 read-only terminal lifecycle hardening — 2026-12-27

**Scope:** make terminal initialization, repeated connection checks and shutdown failures deterministic without weakening Demo-only identity enforcement.

### Implementation
- Added explicit `_initialized` state, separate from the verified `_connected` state.
- Repeated `connect()` calls while connected revalidate the account snapshot without reinitializing the terminal.
- If an initialized terminal is no longer verified, a subsequent connect must close the prior session before reinitializing.
- `close()` clears the verified-connected state before shutdown; if shutdown raises, initialization state is retained so cleanup can be retried.
- If account verification fails during connect and shutdown also fails, the original safety exception remains primary and the cleanup error is chained as its cause.
- Public account snapshot reads now perform one identity check and invalidate the connected state when the read/guard fails.

### Automated evidence
- Added tests for idempotent connect, failed-shutdown retry, and preservation of the Demo identity violation when cleanup fails.
- CI run [52076817854](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076817854), commit `36b0cc88ffafe32cd42fb4f200a3c69012fcebc6`: **412 passed, 10 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration passed.

### Remaining limitations
- CI uses a mocked MT5 module. Actual terminal path discovery, Alpari terminal startup/restart, broker disconnect/reconnect, Windows service behavior and shutdown behavior on the target machine remain commissioning tasks.


## B.53 MT5 history ordering and UTC-boundary fault injection — 2026-12-27

**Scope:** prove that malformed history batches are rejected at the persistence boundary, even when they bypass the MT5 adapter's normalizer.

### Automated coverage
- Added a reversed-bar-order test; the persistence bridge rejects the batch as non-chronological before writing any instrument or market row.
- Added a duplicate-open-timestamp test at the persistence boundary; duplicate rows are rejected before writes.
- Added a non-UTC event-time test; local-offset timestamps are rejected rather than silently relabeled as UTC.
- Added a requested-limit mismatch test; the fetched batch must report the same request limit supplied by the collector.
- Each persistence rejection test asserts zero instrument and market-record rows after failure.

### CI evidence
- CI run [52077202781](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52077202781), commit `e58340c61771af7b469fe014e3df5b194b461f65`: **416 passed, 10 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration passed.

### Remaining limitations
- Actual broker history depth, terminal Max bars setting, symbol/timeframe availability and any need for deeper paging still require target Alpari commissioning. Collection-run metrics/audit logging also remain open.


## B.54 Agent 01 collection telemetry and atomic multi-pair persistence — 2026-12-27

**Scope:** provide traceable collection-run correlation and prevent partial writes when persistence fails after one or more requested symbol/timeframe pairs have already been staged.

### Implementation
- Extended `HistoryIngestionReport` with optional `collection_run_id`, UTC start/finish timestamps and duration fields; direct single-batch persistence remains backward-compatible through defaults.
- `MarketDataCollector.collect` creates one run ID and emits structured `market_data_collection_started`, `market_data_collection_failed` and `market_data_collection_staged` events.
- Logs include requested symbols/timeframes, max-bars limit, pair counts, elapsed time, failure phase and aggregate inserted/revised/duplicate/rejected/quality/gap/limit metrics.
- Successful completion is labelled **staged**, not committed, because the caller owns the outer SQLAlchemy transaction. The run ID and timing fields are attached to every returned pair report.
- All broker fetches still finish before persistence. The complete multi-pair persistence phase now runs inside one `session.begin_nested()` savepoint. If any pair fails, the savepoint rolls back every pair's writes; the caller retains ownership of the outer transaction and final commit/rollback.

### Automated evidence
- Tests assert fetch-all-before-persist ordering, shared run ID across reports, structured start/staged events, and fetch-failure phase logging.
- A persistence-failure test lets the first pair write instrument/contract rows, forces the second pair to fail, then verifies that instrument, contract-revision and market-record tables remain empty even after the caller commits the outer transaction.
- CI run [52078304282](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52078304282), commit `3bb34b813fea4b97f920714c8414912cbf80244b`: **417 passed, 10 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration passed.

### Remaining limitation
- Run correlation is currently in structured logs and returned reports, not a durable database run ledger. Since the caller owns the outer transaction, a future durable audit design must distinguish fetch success, persistence staged, committed and rolled-back outcomes without opening a DB transaction during broker I/O.


## B.55 Agent 02 point-in-time, snapshot-manifest and legacy replay hardening — 2026-12-27

**Scope:** make the Agent 02 snapshot contract canonical and versioned, preserve Agent 06 revalidation for pre-versioned snapshots, and close point-in-time edge cases around forming bars.

### Implementation
- Replaced Agent 02's duplicate market-record manifest builder with the shared `market_record_snapshot_member` contract used by other snapshot consumers.
- Added query-spec `manifest_version=market-member-v1` so new immutable snapshot identities cannot collide with pre-versioned snapshots that used a different record-ID encoding.
- Preserved the legacy Agent 02 manifest/query-spec path when Agent 06 revalidates a snapshot without a manifest version. This reproduces the previous colon-delimited member IDs and the original replay-delay value. Unsupported explicit manifest versions fail closed.
- Canonicalized the inactive replay delay to `0.0` in observed mode because it does not affect observed-mode data selection; replay delay remains active in `bar_close_replay` mode. Agent 06 revalidation passes the stored manifest version to Agent 02.
- Moved nominal candle-close filtering before quality-flag rejection so a forming candle cannot invalidate an otherwise valid point-in-time feature set.

### Automated evidence
- Unit tests cover as-of selection, late revisions, forming-bar exclusion, quality-flagged closed-bar rejection, observed-mode replay-delay identity, shared manifest identity and legacy Agent 02 snapshot revalidation.
- Snapshot tests verify content-hash tampering detection and fail-closed behavior when members change for an existing snapshot identity.
- PostgreSQL tests cover append-only feature/snapshot persistence and concurrent Agent 02 feature persistence idempotency.
- CI run [52080895839](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52080895839), commit `e96144a4ad6f12d2ce8a428336c824eec2ecf53d`: **425 passed, 12 skipped** on Windows Python 3.11/3.12/3.13; Ruff lint/format, strict mypy and dashboard JavaScript passed; PostgreSQL migration/integration passed.

### Remaining audit work
- Full numerical/warm-up review of indicators, volatility/regime and market-structure calculations remains open, as do sample-size/data-quality threshold review and report explainability.


---

## Living project completion checklist

The detailed, task-level execution inventory is maintained in [`PROJECT_COMPLETION_CHECKLIST.md`](PROJECT_COMPLETION_CHECKLIST.md). It covers all 17 project workstreams and their granular acceptance tasks. Use that checklist to track implementation status and evidence; this plan remains the technical milestone and engineering record.

**Tracking rule:** update the checklist only after verifying implementation, tests and any required operator/target-machine evidence. An unchecked task means NOT AUDITED, not automatically NOT IMPLEMENTED. Development continues on `main` only; no live trading is authorized.


## B.56 Agent 01/03 audit transaction-end hardening and feed identity validation — 2026-12-27

**Scope:** close transaction-lifecycle gaps discovered while reconciling the durable collection audit against actual SQLAlchemy Session behavior. This remains within M4.

### Implementation
- Agent 01 and Agent 03 now use one persistent set of transaction listeners per SQLAlchemy Session, with a pending-outcome queue drained after the caller's outer commit or rollback. Reusing a Session no longer registers a new listener set for every collection run.
- Both collectors observe `after_transaction_end` as a fallback. SQLAlchemy `Session.close()` implicitly rolls back an open outer transaction without emitting `after_rollback`; an undrained pending outcome is therefore recorded as `rolled_back`.
- Agent 03 retains the audit session factory with each queued outcome, so a Session reused by different runner instances does not accidentally route an outcome through a prior factory.
- Failure to append `news.feed.staged` now attempts a safe `news.feed.failed` record with phase `audit_staged`; the caller's eventual transaction outcome is still recorded independently.
- Unexpected fetcher and parser exceptions are audited using only phase and exception type, then re-raised. They are not silently converted into ordinary source-level feed errors.
- Article identity must come from a stable feed ID/GUID or an absolute HTTPS article link. Title-only fallback is rejected to avoid merging unrelated same-title articles. Duplicate identities within one feed are rejected instead of producing ambiguous same-run revisions.
- RSS 2.0 and Atom parser paths are covered separately; publication/update timestamps and Atom `link href` values are normalized through the same validated article contract.
- The read-only Agent 03 source-health projection now applies its bounded event-history window per source using a partitioned row-number query; a high-volume feed cannot consume the global limit and hide quieter sources.

### Regression coverage added
- Reuse of one Agent 03 Session across multiple committed collection runs without accumulating listeners.
- Agent 03 staged-audit failure followed by caller commit, and implicit rollback when the Session is closed with staged rows.
- Agent 01 implicit rollback audit when the caller closes a Session with staged collection rows.
- Missing stable article identity, duplicate identity in one feed, and unexpected fetch/parse exceptions with safe audit payloads.

### Validation status
- CI validation is pending for the current `main` head. Do not treat this section as CI-verified until the Windows Python matrix, Ruff lint/format, strict mypy and PostgreSQL integration all pass.




---

## B.57 Agent 03 Atom alternate-link selection — 2026-12-27

**Scope:** prevent Atom feed metadata links from being persisted as the canonical article URL.

### Finding and correction
- The previous parser selected the first Atom link element regardless of its relation. Atom entries commonly include a self link and may include enclosure or alternate representations; feed element order is not a reliable indication of the article URL.
- Added explicit alternate-link selection. Links with relation self or enclosure are ignored. When multiple alternate links exist, HTML/XHTML is preferred over machine-readable representations; otherwise the first alternate is retained.
- RSS item links remain compatible because an omitted Atom relation defaults to alternate.
- A stable article ID remains sufficient when an entry has no alternate URL; the parser does not incorrectly persist the Atom self URL as the article URL.

### Regression coverage
- Atom self link before alternate links, with enclosure and multiple alternate media types; verifies HTML article URL selection.
- Atom entry with only a self link; verifies that no article URL is fabricated.

### Validation status
- Implementation and focused tests are committed on main. Full Windows Python matrix, Ruff lint/format, strict mypy and PostgreSQL integration validation are pending; do not mark Agent 03 complete until CI and the remaining operator/source-approval gates are reconciled.


---

## B.58 Agent 03 shared-host rate-limit consistency — 2026-12-27

**Scope:** enforce a consistent minimum request interval when multiple configured feeds share one upstream host.

### Finding and correction
- The previous runner applied the current feed's interval to the shared host. If a feed configured with a longer interval ran before another feed on the same host configured with a shorter interval, the later request could violate the stricter source policy.
- The runner now calculates the maximum configured minimum interval across all enabled feeds for each normalized host and applies that interval to every request to that host within the runner instance.
- Host normalization uses IDNA ASCII form, lowercase and trailing-dot removal so equivalent host spellings share one limiter.
- The limiter remains process/runner-instance scoped. It is not a distributed cross-process rate limiter; deployments running multiple collector processes against the same provider still need a shared coordination mechanism before that topology is approved.

### Regression coverage
- Two feeds on one host with 5-second and 1-second policies are collected in sequence. A deterministic monotonic clock verifies that the second request waits the strictest 5-second interval.

### Validation status
- Implementation and regression test are committed on main. Full CI validation is pending. Agent 03 remains in progress pending the complete audit and operator approval of source terms/rate limits.


---

## B.59 Agent 03 Retry-After compliance and bounded inline waiting — 2026-12-27

**Scope:** avoid retrying a provider before its requested Retry-After time while preventing one long wait from blocking the complete collection batch.

### Finding and correction
- The previous runner capped every computed retry delay at 60 seconds. That could shorten a provider-supplied Retry-After value and send another request too early.
- Retry/backoff delays up to 60 seconds are now honored in full.
- If the required delay exceeds the 60-second inline-wait budget, the source is recorded as failed with phase retry_deferred for this invocation; the runner does not retry it early and proceeds to other feeds. A later scheduled invocation can try again.
- The 60-second value is an execution policy, not a provider rate-limit override. No source request is made before the provider's requested delay.

### Regression coverage
- A source requesting a 90-second Retry-After is attempted exactly once, is not slept for only 60 seconds, and does not prevent a subsequent healthy source from being collected.

### Validation status
- Implementation and focused test are committed on main. Full CI validation is pending.


---

## B.60 Agent 03 runner regression lint/format coverage — 2026-12-27

**Scope:** ensure the dedicated Agent 03 runner fault-isolation test module is covered by the repository's explicit Ruff quality gates.

### Finding and correction
- The repository CI runs the complete pytest suite, but Ruff lint and format commands use explicit path lists.
- The new/expanded tests/test_agent_03_runner_fault_isolation.py module was not included in those explicit Ruff path lists.
- Added the module to both Ruff lint and Ruff format scopes. This prevents a test module from passing pytest while remaining outside the configured style gates.

### Validation status
- CI configuration and checklist evidence are committed on main. The complete CI run for the current head is pending.


---

## B.61 Agent 03 deferred-retry loop termination — 2026-12-27

**Scope:** ensure a source deferred by a long Retry-After value is not attempted again in the same collection invocation.

### Finding and correction
- The first CI run of the long-delay regression found that the runner recorded the deferred failure but then continued the retry loop, causing repeated requests despite the deferral decision.
- Added an explicit loop exit after recording a retry_deferred outcome. The collector now attempts that source once in the current invocation and proceeds to the next configured source.
- The regression asserts exactly one request for the deferred source, no early sleep/retry, and successful collection of the following healthy source.

### Validation status
- The correction is committed on main. A complete CI run against the corrected head is pending.


---

## B.62 Agent 03 XML encoding and DTD guard hardening — 2026-12-27

**Scope:** close an encoding-based bypass of the RSS/Atom parser's DTD/entity declaration rejection.

### Finding and correction
- The original DTD/entity scan searched raw bytes for ASCII-compatible declaration tokens. UTF-16/UTF-32 XML can interleave NUL bytes in markup and bypass that scan.
- The parser now rejects payloads containing NUL bytes before running the DTD/entity declaration scan. UTF-8 and other ASCII-compatible XML encodings remain supported; UTF-16/UTF-32 are explicitly rejected.
- This keeps the existing bounded payload and article-count protections and ensures a DTD declaration cannot evade the current byte-level guard merely by changing XML encoding.

### Regression coverage
- Added a UTF-16 encoded document containing a DTD and entity declaration; parsing must fail with an explicit unsupported-encoding error before XML expansion.

### Validation status
- The code and regression are committed on main. Full CI validation is pending.


---

## B.63 Agent 03 runner test Ruff cleanup — 2026-12-27

**Scope:** resolve the lint findings revealed after the dedicated runner test module was added to CI's explicit Ruff scope.

### Finding and correction
- The first CI run with the expanded Ruff scope correctly identified unsorted imports and an unnecessary default UTF-8 encode call in the runner test fixture.
- Reordered imports to the repository's Ruff/isort convention and expressed the XML fixture directly as bytes literals.
- No production behavior changed in this cleanup.

### Validation status
- Ruff findings are corrected on main. A complete CI run against the current head is pending.


---

## B.64 Agent 03 runner test import-order follow-up — 2026-12-27

**Scope:** resolve the remaining Ruff import-order finding after the initial test-fixture cleanup.

### Finding and correction
- The follow-up CI run confirmed the bytes-fixture correction and unit tests passed, but Ruff/isort required the Agent 03 module imports in a different lexical order.
- Reordered the imports to the exact Ruff-preferred order. No runtime behavior changed.

### Validation status
- The final import-order correction is committed on main. A new complete CI run is pending.


---

## B.65 Agent 03 runner test import grouping follow-up — 2026-12-27

**Scope:** match the repository's configured Ruff/isort grouping for pytest and application imports.

### Finding and correction
- The second CI run showed that the remaining import-order issue was the blank-line grouping between pytest and app imports, not the lexical order of the app modules.
- Removed the extra group separator to match the repository's configured import classification. No runtime behavior changed.

### Validation status
- The correction is committed on main. A complete CI run against the current head is pending.


---

## B.66 Agent 03 runner test formatter spacing cleanup — 2026-12-27

**Scope:** resolve the two top-level test-function spacing differences reported by Ruff format.

### Finding and correction
- After Ruff lint passed, Ruff format identified one excessive blank-line sequence and one missing top-level function separator in the dedicated runner test module.
- Normalized both boundaries to the repository formatter's expected two blank lines between top-level functions.
- No runtime behavior changed.

### Validation status
- The formatter correction is committed on main. A complete CI run against the current head is pending.


---

## B.67 Agent 03 code-level audit reconciliation — 2026-12-27

**Scope:** reconcile the Agent 03 News Collector implementation, regression coverage, PostgreSQL acceptance and current CI evidence after the B.57–B.66 hardening work.

### Verified code-level outcome
- Atom article URL selection now follows alternate-link semantics and prefers HTML/XHTML over machine-readable alternate representations; self and enclosure links are not misclassified.
- The parser rejects UTF-16/32 payloads before its byte-level DTD/entity scan, while retaining UTF-8 and other ASCII-compatible XML encodings.
- Per-host minimum intervals use the strictest configured interval across enabled feeds sharing that host within one runner instance.
- Retry-After values are never shortened. Delays over the 60-second inline-wait budget are deferred to a later scheduled invocation, and the current retry loop exits immediately after recording the deferral.
- The dedicated Agent 03 runner regression module is included in both Ruff lint and Ruff format CI scopes.
- Existing revision identity, content-hash, point-in-time correction, append-only PostgreSQL, restart idempotency, durable audit and health-projection behavior remain covered.

### Final automated evidence
- CI run [52124787867](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52124787867), code head bf15962c3bf5cb502d59bf52a048ddcb8295ecec.
- Windows Python 3.11, 3.12 and 3.13: **467 passed, 15 skipped** on each version.
- PostgreSQL migrations/integration: **15 passed**.
- Ruff lint and format passed; strict mypy reported no issues in 65 source files; dashboard JavaScript syntax validation passed.
- All four CI jobs completed successfully.

### Remaining external/runtime gates
- Operator approval of the enabled news-source allowlist and each provider's current terms/rate limits is still required before production collection.
- Rate limiting is runner-instance scoped, not distributed across multiple collector processes.
- Provider-specific API adapters are not included because the current V1 registry uses official RSS/Atom feeds; adding non-RSS APIs requires a separately reviewed adapter and source-terms decision.

**Status:** Agent 03 code-level audit is VERIFIED COMPLETE. The production source-approval gate remains BLOCKED pending operator approval. This does not close the full M4 milestone or authorize M5.


---

## B.68 Agent 04 PostgreSQL append-only assessment protection — 2026-12-27

**Scope:** protect persisted Agent 4 assessments against in-place mutation or deletion at the database layer.

### Finding and correction
- The initial PostgreSQL migration created the news_assessments table but did not attach the shared immutable-row trigger to it. News article revisions were protected, while assessments could still be updated or deleted by direct SQL.
- Added migration 0010_news_assessments_append_only, which attaches the existing reject_immutable_row_mutation() trigger to news_assessments for both UPDATE and DELETE.
- Added a PostgreSQL integration regression that inserts a unique assessment, attempts both UPDATE and DELETE, and verifies that the original model version and assessment payload remain intact.
- The migration is additive; no historical rows are rewritten, and the shared trigger function is reused.

### Validation status
- Migration and PostgreSQL regression are committed on main. The complete CI run, including migration upgrade and the new live PostgreSQL test, is pending.


---

## B.69 Agent 04 migration quality-gate coverage — 2026-12-27

**Scope:** ensure the new migration is covered by the repository's explicit Ruff lint and format paths.

### Finding and correction
- CI uses explicit file lists for Ruff rather than linting every migration automatically.
- Added migrations/versions/0009_news_assessments_append_only.py to both Ruff lint and Ruff format scopes, alongside migrations 0007 and 0008.

### Validation status
- CI scope and checklist evidence are committed on main. Full CI validation is pending.


---

## B.70 Agent 04 migration/test formatter cleanup — 2026-12-27

**Scope:** apply the two exact Ruff format adjustments reported for migration 0010 and its PostgreSQL regression.

### Finding and correction
- Ruff lint passed. Ruff format identified a compact one-line downgrade statement and a compact one-line SQL text wrapper as the expected canonical formatting.
- Applied both formatting changes without changing migration or test semantics.

### Validation status
- Formatting corrections are committed on main. A complete CI run against the current head is pending.


---

## B.71 Agent 04 Alembic revision identifier length correction — 2026-12-27

**Scope:** keep the new migration identifier compatible with Alembic's default version table column width.

### Finding and correction
- The initial descriptive revision identifier exceeded Alembic's default 32-character version_num width.
- Renamed the migration file to 0010_news_assessment_immutable.py and shortened its revision identifier to 0010_news_assessment_immutable (30 characters), retaining 0008_instrument_contract_history as its parent.
- Updated both explicit Ruff CI path lists to reference the final filename. The migration body and trigger semantics are unchanged.

### Validation status
- The corrected migration identity and CI paths are committed on main. Full migration and CI validation is pending.


---

## B.72 Agent 04 assessment cache lookup index — 2026-12-27

**Scope:** avoid a full scan when reusing the latest assessment for a specific immutable article revision and model version.

### Finding and correction
- The cache lookup filters by article_revision_id and model_version, then orders by created_at_utc and id descending with LIMIT 1. The original news_assessments table had no supporting composite index.
- Added ix_news_assessment_revision_model_created over article_revision_id, model_version, created_at_utc and id to the SQLAlchemy model and migration 0010.
- Added a PostgreSQL schema assertion verifying that the migration creates the index. The index is removed by the migration downgrade.

### Validation status
- Model, migration and schema regression are committed on main. Full CI validation is pending.


---

## B.73 Agent 04 mandatory evidence-span validation — 2026-12-27

**Scope:** prevent an analysis from being marked analyzed when the model returns no source-grounded evidence.

### Finding and correction
- The analyzer rejected fabricated evidence spans, but an empty evidence_spans tuple passed validation and could still be persisted as an analyzed result.
- The analyzer now abstains with evidence_validation_failed when evidence_spans is empty or when any span is blank or absent from the exact article text.
- Added a regression using otherwise schema-valid model output with an empty evidence list; it must abstain and return no directional claim.

### Validation status
- Analyzer and regression are committed on main. Full CI validation is pending.


---

## B.74 Agent 04 evidence-aware assessment cache validation — 2026-12-27

**Scope:** prevent legacy or corrupted cached assessments from bypassing the analyzer's mandatory evidence-span rule.

### Finding and correction
- The analyzer now abstains when a fresh model response contains no evidence spans. However, the service's cache path previously reused any prior assessment marked analyzed, without rechecking that its evidence spans were non-empty and present in the exact stored article summary.
- Cache reuse now requires an analyzed assessment to contain at least one nonblank evidence span and every span must be an exact substring of the stored summary.
- Explicit llm_disabled abstentions remain cacheable; invalid-output and unavailable-model abstentions remain retryable.
- Added a regression that simulates a legacy/corrupted cached analyzed assessment with an empty evidence list and verifies that Agent 4 calls the provider again and appends a new evidence-backed assessment.

### Validation status
- Service and regression are committed on main. Full CI validation is pending.


---

## B.75 Agent 04 migration chain reconciliation — 2026-12-27

**Scope:** attach the news-assessment immutability migration to the repository's existing Alembic head.

### Finding and correction
- Repository inspection found an existing migration 0009_audit_append_only, also descending from 0008_instrument_contract_history. The first Agent 04 migration was therefore a parallel head, which caused alembic upgrade head to fail with multiple heads.
- Replaced the parallel migration with 0010_news_assessment_immutable (revision identifier length 30), whose down_revision is 0009_audit_append_only.
- Updated both Ruff CI path lists and reconciled checklist/implementation-plan references. The existing 0009 migration is preserved unchanged.

### Validation status
- The Alembic graph now has one intended linear chain: 0008 → 0009_audit_append_only → 0010_news_assessment_immutable. PostgreSQL upgrade and full CI validation are pending.


---

## B.76 Agent 04 evidence-cache guard formatter follow-up — 2026-12-27

**Scope:** apply the single Ruff format adjustment reported after the first successful PostgreSQL migration run.

### Finding and correction
- PostgreSQL migration upgrade and all 16 integration tests passed, including the new append-only UPDATE/DELETE test.
- Ruff lint passed. Ruff format requested the boolean cacheability expression to be wrapped in its canonical form; the expression has been reformatted without changing behavior.

### Validation status
- The formatting-only correction is committed on main. A complete CI run against the current head is pending.


---

## B.77 Agent 04 persisted lifecycle and evidence-cache acceptance — 2026-12-27

**Scope:** reconcile the final Agent 04 migration, evidence validation, cache eligibility and PostgreSQL concurrency behavior against CI.

### Verified outcome
- Migration 0010 is linear after the existing 0009_audit_append_only migration. It installs the append-only trigger on news_assessments and the composite latest-assessment lookup index; ORM metadata and schema assertions match.
- PostgreSQL tests prove UPDATE and DELETE are rejected, and the concurrent assessment test proves two simultaneous requests produce one model call and one persisted assessment.
- Fresh model responses with empty, blank or fabricated evidence spans abstain. Cached analyzed assessments are reused only when their evidence is non-empty and exactly present in the stored article summary.
- Persisted article content hashes are verified before cache reuse. Model version and immutable source metadata hash remain part of the cache identity.
- Invalid/unavailable model responses remain retryable; explicit llm_disabled abstention remains cacheable.

### Final automated evidence
- CI run [52126833955](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52126833955), code head 01bb043491b1bf667c3fc3eaf094ccc66a3ef2ed.
- Windows Python 3.11, 3.12 and 3.13: **469 passed, 16 skipped** on each version.
- PostgreSQL migrations/integration: **16 passed**; Alembic upgrade succeeded with the single chain 0008 → 0009_audit_append_only → 0010_news_assessment_immutable.
- Ruff lint/format, strict mypy (65 source files) and dashboard JavaScript validation passed.

### Remaining Agent 04 gates
- Target-Windows local model runtime/health and model-quality/latency benchmarks remain open.
- Structured classification still needs a controlled event taxonomy, canonical instrument mapping, explicit relevance/materiality/confidence semantics and a bounded short/medium/long horizon vocabulary before Agent 04 can be considered fully complete.

**Status:** persistence, evidence and concurrency controls are CI-verified. Agent 04 remains in progress on semantic-contract and runtime-quality gates.


---

## B.78 Agent 04 semantic contract v1.1 — 2026-12-27

**Scope:** replace free-form impact classification with a bounded, machine-consumable semantic contract while keeping calibration claims explicit.

### Schema changes
- Bumped the persisted assessment schema to 1.1. Legacy schema 1.0 cache entries are bypassed and reanalyzed rather than parsed as current results.
- Event category is a controlled taxonomy covering central-bank, inflation, employment, growth, fiscal, geopolitical, energy/commodities, corporate, regulatory, financial-stability, trade, supply-chain, macro, other and unclassified categories. Common aliases are normalized before validation.
- Sentiment and direction are Literal enums. Impact horizon is restricted to immediate, intraday, short_term, medium_term, long_term or unknown; common hyphen/space aliases are normalized.
- Relevance and materiality are required probabilities. Confidence is derived as 1 - uncertainty so the model cannot supply an inconsistent confidence value.
- semantic_scores_calibrated is forced false. Source reliability remains neutral at 0.5 and uncalibrated.
- Entity/instrument lists are bounded and deduplicated. Instrument tokens are validated without changing case-sensitive broker suffixes; canonical mapping against the configured Instrument universe remains a separate gate.
- Evidence spans are capped at 16; the existing non-empty/exact-substring rule remains mandatory.

### Regression coverage
- Tests cover taxonomy alias normalization, horizon normalization and rejection, case-preserving instrument deduplication, confidence derivation, required relevance/materiality and invalid-model abstention.

### Validation status
- Schema, analyzer, cache-compatibility logic, fixtures and tests are committed on main. Full CI validation is pending.


---

## B.79 Agent 04 confidence and calibration-claim guardrails — 2026-12-27

**Scope:** prevent the local model from self-asserting calibrated confidence or source/semantic reliability.

### Finding and correction
- Confidence is now derived from uncertainty as 1 - uncertainty. The analyzer discards any provider-supplied confidence before validation.
- Schema 1.1 rejects a stored confidence that does not equal 1 - uncertainty.
- The analyzer overwrites provider-supplied source_reliability with 0.5 and forces both source_reliability_calibrated and semantic_scores_calibrated to false.
- Schema 1.1 validation rejects any persisted result that claims either score family is calibrated or changes the neutral source-reliability value.
- Regression coverage deliberately supplies an overconfident score and false calibration claims; the stored result must contain the derived confidence and uncalibrated flags.

### Validation status
- Analyzer and regression are committed on main. Full CI validation is pending.


---

## B.80 Agent 04 model-output/persisted-schema separation — 2026-12-27

**Scope:** prevent the local model from being asked to generate identity and provenance fields that the application already knows.

### Finding and correction
- The previous provider contract passed the full persisted NewsIntelligence JSON schema to the model. That schema included article_key, model_version, assessed_at_utc, source reliability and provenance hashes, even though the analyzer overwrote/injected those fields after the model response.
- Added NewsIntelligenceOutput as the provider-facing schema containing only semantic analysis fields. NewsIntelligence extends it with application-owned identity, timestamp, model version, source provenance, derived confidence and calibration flags.
- The analyzer now passes NewsIntelligenceOutput.model_json_schema() to the provider, then injects and validates persisted provenance separately.
- Added a schema regression proving required semantic fields are exposed to the provider while application-owned provenance fields are absent.

### Validation status
- Schema boundary and regression are committed on main. Full CI validation is pending.


---

## B.81 Agent 04 schema regression formatter follow-up — 2026-12-27

**Scope:** resolve the single Ruff format finding after the semantic schema v1.1 tests were added.

### Finding and correction
- The first CI run executed the expanded suite successfully: 475 passed, 16 skipped on Windows; PostgreSQL migration/integration completed 16 passed; Ruff lint passed.
- Ruff format requested one compact assertion line in the model-output/persisted-schema regression. The assertion has been reformatted without changing the test.

### Validation status
- Formatting correction is committed on main. A complete CI run against the current head is pending.


---

## B.82 Agent 04 semantic contract v1.1 CI acceptance — 2026-12-27

**Scope:** reconcile the final schema v1.1, provider/persistence boundary and regression suite against the successful CI run.

### Verified outcome
- Provider-facing NewsIntelligenceOutput contains only model-generated semantic fields; NewsIntelligence adds article identity, model version, timestamp and source provenance.
- Event categories and impact horizons are controlled vocabularies with alias normalization. Sentiment and direction are Literal values. Entity/instrument lists are bounded and deduplicated; broker suffix case is preserved.
- Relevance and materiality are required. Confidence is derived from uncertainty. Provider-supplied confidence, source-reliability and calibration flags are overwritten; schema validation rejects inconsistent or falsely calibrated persisted scores.
- Legacy schema 1.0 assessments are bypassed and reanalyzed. Cached schema 1.1 assessments require valid, exact evidence spans.
- Canonical instrument resolution against the configured instrument universe remains a downstream integration gate; historical score calibration and target-Windows model-quality/latency tests remain open.

### Final automated evidence
- CI run [52128938700](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52128938700), head 62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3.
- Windows Python 3.11, 3.12 and 3.13: **475 passed, 16 skipped** on each.
- PostgreSQL migrations/integration: **16 passed**; one Alembic head; assessment UPDATE/DELETE rejected.
- Ruff lint/format, strict mypy (65 source files) and dashboard JavaScript validation passed.

**Status:** Agent 04 semantic schema and persistence controls are CI-verified. Agent 04 as a whole remains in progress pending instrument-universe integration, calibration evidence and target-Windows model runtime/quality validation.


## B.83 Phase 00 source reconciliation — current runtime and model policy (2026-12-29)

**Supersedes historical runtime recommendations where they conflict:** earlier sections (including B.17 and architecture sketches) described Ollama as a candidate or preferred runtime. Those entries are retained as historical decision context and are not the current v1 implementation requirement.

- The operator-approved v1 local inference runtime is Unsloth Desktop/Studio through its OpenAI-compatible local API.
- Do not add an Ollama dependency, Ollama-specific configuration, or cloud LLM fallback to the trading decision path.
- Keep the provider interface runtime-neutral; Unsloth is the current required deployment target, not a reason to hard-code vendor behavior into agent logic.
- Statistical/rule-based Agent 05 methods are transparent baselines. They must not be presented as the final AI forecasting capability. Candidate ML/DL/local-model methods require point-in-time, cost-aware, out-of-sample comparison before acceptance.
- PostgreSQL is mandatory; Redis is not a v1 dependency. CPU-first, GPU-optional remains binding.
- The current source tree includes Agent 05–10 and Supervisor/dashboard components, but code presence does not itself authorize a milestone or clear target acceptance.
- Evidence: MASTER_SPECIFICATION.md, LOCAL_AI_INFRASTRUCTURE.md, KNOWN_ISSUES_AND_DECISIONS.md, pyproject.toml, .env.example, and the local inference adapter/factories.

