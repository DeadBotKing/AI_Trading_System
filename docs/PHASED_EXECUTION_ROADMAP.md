# Phased Execution Roadmap

**Repository:** DeadBotKing/AI_Trading_System  
**Canonical branch:** `main` only  
**Purpose:** The single operational index for executing the project phase by phase.  
**Rule:** A phase is not complete because code or documentation exists. It closes only when its exit criteria, tests, evidence and required operator approvals are recorded.

## How to use this roadmap

1. Work on one phase at a time. The operator may explicitly authorize a later phase, but dependencies and safety gates still apply.
2. Before starting a phase, refresh `main`, read this roadmap and that phase's document, then inspect the current source, tests and completion checklist.
3. At phase start, publish the phase number, subsection, scope, dependencies and acceptance criteria.
4. Track each task as `NOT AUDITED`, `IN PROGRESS`, `VERIFIED COMPLETE`, `NOT IMPLEMENTED`, `BLOCKED` or `NOT IN V1`.
5. Mark a task complete only with source paths, automated test evidence and target-machine/operator evidence where applicable.
6. At phase end, update this roadmap, the phase document and `PROJECT_COMPLETION_CHECKLIST.md` in the same logical change. Record commit SHA, CI run, test counts and remaining blockers.
7. Do not invent progress percentages. If a percentage is requested, calculate it from an explicitly defined, reconciled task denominator.

## Binding project rules

- Use `main` as the only active development branch. Do not create feature/development branches.
- Version 1 is demo-only. Live-money trading is prohibited in code, configuration, UI, tests and operations.
- Agent 01/MT5 data collection remains read-only. No order capability may be added to the read-only adapter.
- Agent 08 is the deterministic risk authority. Agent 07 is the only order submitter and may be activated only after the explicit operator gate.
- Unsloth Desktop/Studio is the selected local model runtime through its OpenAI-compatible API. No Ollama dependency and no cloud LLM fallback in the trading decision path.
- PostgreSQL is mandatory. Redis is not a v1 dependency.
- CPU-first is the baseline; GPU is optional and must be measured on target hardware.
- Master Supervisor is advisory only. Agent 09 proposes; Agent 10 evaluates; the operator approves promotion.
- Historical evaluation must be chronological and point-in-time, with frozen predictions before outcome reveal and a sealed final holdout.
- Unknown account state, stale data, invalid provenance, missing risk approval or uncertain execution state must fail closed.

## Phase index

| Phase | Name | Main scope | Initial planning status |
|---|---|---|---|
| 0 | Repository audit and execution baseline | Reconcile source, tests, documents, environment and decisions | VERIFIED COMPLETE — see PHASE_00_AUDIT_REPORT.md; target-only blockers remain open |
| 1 | Core foundation and persistence | Contracts, safety core, configuration, PostgreSQL, migrations, audit and point-in-time data | VERIFIED COMPLETE — source-level gates passed; worker-host/target operations remain later-phase gates |
| 2 | MT5 read-only data bridge | Demo identity, broker metadata, quotes, UTC-correct history ingestion, read-only API and target-terminal commissioning | SOURCE-LEVEL VERIFIED — target-PC commissioning and session-calendar evidence remain blocked |
| 3 | Agents 01–04: market and news intelligence | Market data, quantitative features, news collection and news analysis | PARTIAL — full acceptance and external approvals remain |
| 4 | Agents 05–06: forecasting and trading decisions | Forecasts, calibration, multi-timeframe consensus and abstention | SOURCE AUDIT RECORDED — product-level evaluation and Phase 03/05 dependencies remain open |
| 5 | Agents 09–10: research and independent evaluation | Walk-forward replay, leakage prevention, cost model, research and candidate evaluation | SOURCE EXISTS — reconcile and complete acceptance |
| 6 | Agent 08: deterministic portfolio risk | Sizing, exposure limits, approval tokens, daily baseline and kill controls | SOURCE EXISTS — risk acceptance gate remains |
| 7 | Agent 07: MT5 demo execution | Demo-only order validation, submission, reconciliation and protective stops | NOT AUTHORIZED FOR ACTIVATION — operator gate required |
| 8 | Master Supervisor and OpenBot integration | Advisory supervision, evidence-based reviews, AG-UI workspace integration | PARTIAL/RECONCILIATION REQUIRED |
| 9 | API and local dashboard | Authenticated loopback UI, operator workflows, audit and agent status | RECONCILE CURRENT IMPLEMENTATION |
| 10 | Windows packaging and operations | Installer, updater, diagnostics, backup/restore and rollback | OPEN — implementation gaps documented |
| 11 | End-to-end integration and v1 release acceptance | Full demo workflow, security, recovery, evidence and release decision | NOT READY — all upstream gates required |

Initial statuses are planning labels based on the documents inspected while creating this roadmap; they are not release approvals. Reconcile them against current `main` before claiming completion.

## Phase dependency flow

```text
0 Audit
  -> 1 Foundation and persistence
  -> 2 MT5 read-only bridge
  -> 3 Agents 01–04
  -> 4 Agents 05–06
  -> 5 Agents 09–10 evaluation/research
  -> 6 Agent 08 risk
  -> 7 Agent 07 demo execution
  -> 8 Master Supervisor / OpenBot
  -> 9 API / dashboard
  -> 10 Windows packaging / operations
  -> 11 End-to-end acceptance / release
```

Some work can be developed in parallel only when interfaces and safety boundaries are already stable. Phase closure still follows the dependency and acceptance gates above. In particular, execution cannot be enabled before Phases 5 and 6 have passed their required gates and the operator explicitly authorizes Phase 7 activation.

## Phase documents

- [Phase 00 — Repository audit and execution baseline](phases/PHASE_00_REPOSITORY_AUDIT.md)
- [Phase 01 — Core foundation and persistence](phases/PHASE_01_FOUNDATION_AND_PERSISTENCE.md)
- [Phase 02 — MT5 read-only data bridge](phases/PHASE_02_MT5_READ_ONLY_BRIDGE.md)
- [Phase 03 — Agents 01–04: market and news intelligence](phases/PHASE_03_AGENTS_01_04.md)
- [Local Model Evaluation Record — 2026-12-30](LOCAL_MODEL_EVALUATION_2026-12-30.md)
- [AI Model Architecture and Agent Mapping](AI_MODEL_ARCHITECTURE.md)
- [Phase 04 — Agents 05–06: forecasting and decisions](phases/PHASE_04_FORECASTING_AND_DECISIONS.md)
- [Phase 05 — Agents 09–10: research and evaluation](phases/PHASE_05_RESEARCH_AND_EVALUATION.md)
- [Phase 06 — Agent 08: deterministic portfolio risk](phases/PHASE_06_PORTFOLIO_RISK.md)
- [Phase 07 — Agent 07: MT5 demo execution](phases/PHASE_07_DEMO_EXECUTION.md)
- [Phase 08 — Master Supervisor and OpenBot integration](phases/PHASE_08_SUPERVISOR_OPENBOT.md)
- [Phase 09 — API and local dashboard](phases/PHASE_09_API_DASHBOARD.md)
- [Phase 10 — Windows packaging and operations](phases/PHASE_10_WINDOWS_DEPLOYMENT.md)
- [Phase 11 — End-to-end integration and v1 release](phases/PHASE_11_RELEASE_ACCEPTANCE.md)

## Standard phase completion report

Every phase report must include:
- Phase and subsection IDs.
- Task status and checklist IDs.
- Source/document paths changed.
- Tests and exact results (including skips/warnings).
- CI run URL and exact commit SHA.
- Target-machine evidence and operator approval, or an explicit statement that they remain pending.
- Safety review and unresolved blockers.
- Next eligible phase and its prerequisites.

## Source-of-truth hierarchy

1. Binding decisions and product scope: `MASTER_SPECIFICATION.md`, `KNOWN_ISSUES_AND_DECISIONS.md` and approved decision records.
2. Current task status: `PROJECT_COMPLETION_CHECKLIST.md`, reconciled against current source/tests.
3. Phase order and exit gates: this roadmap and the relevant `phases/PHASE_XX_*.md`.
4. Detailed interfaces: API/event contracts, database reference and agent implementation reference.
5. Operating commands: `OPERATIONS_RUNBOOK.md`, revalidated against current scripts and `--help`.

If these documents conflict, do not silently choose one: record the conflict, inspect source and ask the operator when it changes approved product scope or safety policy.
