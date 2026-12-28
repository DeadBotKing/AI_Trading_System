# Developer Build Manual — AI Trading System

**Document type:** Developer handoff and implementation manual  
**Repository:** DeadBotKing/AI_Trading_System  
**Canonical branch:** main (single active development branch)  
**Status:** Source-reconciled handoff manual; this is not a declaration that the product is complete.

> This document is the technical implementation manual. The authoritative phase sequence and phase-by-phase exit criteria are maintained separately in [PHASED_EXECUTION_ROADMAP.md](PHASED_EXECUTION_ROADMAP.md). Actual behavior is determined by checked-out source, migrations and tests. Where documents disagree, stop and resolve the discrepancy rather than guessing.

---

## 0. How to use this manual

### 0.1 Phase-first execution

Before starting any implementation task:

1. Open [PHASED_EXECUTION_ROADMAP.md](PHASED_EXECUTION_ROADMAP.md).
2. Open the corresponding detailed document under [phases/](phases/).
3. Confirm dependencies, entry conditions, work packages and exit criteria.
4. Refresh `main`; inspect current source, tests and relevant checklist entries.
5. Announce the exact phase/subsection and bounded task before implementation.
6. Update the phase document and `PROJECT_COMPLETION_CHECKLIST.md` with evidence when work is complete.

Do not skip phases simply because some later-phase code already exists. Existing code must be audited and accepted against the relevant phase criteria. A phase may be worked on only when its dependencies and safety gates are satisfied or the operator explicitly authorizes a scoped exception.

### 0.2 Required technical reading order

Before changing code, read:

1. [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md) — first-day instructions and handoff status.
2. This manual.
3. [PHASED_EXECUTION_ROADMAP.md](PHASED_EXECUTION_ROADMAP.md) — phase order and acceptance gates.
4. The authorized phase document under [phases/](phases/).
5. README.md — scope, current summary and setup.
6. MASTER_SPECIFICATION.md — approved product behavior and constraints.
7. SYSTEM_ARCHITECTURE.md — layers and component boundaries.
8. AGENTS_SPECIFICATION.md — ten-agent responsibilities and contracts.
9. DATA_AND_DATABASE.md — persistence, transactions and point-in-time rules.
10. TRADING_AND_RISK.md — risk and demo-execution rules.
11. BACKTESTING_PROTOCOL.md — sequential reveal and leakage prevention.
12. LOCAL_AI_INFRASTRUCTURE.md — local inference requirements.
13. PROJECT_COMPLETION_CHECKLIST.md and the focused source/tests for the component being changed.

IMPLEMENTATION_PLAN.md contains historical review notes and later decisions. Do not treat every early statement as current. Read its revision notes and latest implementation sections, then compare them with source and the checklist.

### 0.3 Source-of-truth hierarchy

When information differs, use this order:

1. Explicit operator-approved product and safety decisions in current specifications and later approved decision records.
2. Current executable source code, database migrations and tests for what is implemented.
3. Current focused technical specifications for intended behavior not yet implemented.
4. PROJECT_COMPLETION_CHECKLIST.md for audited completion state and evidence.
5. PHASED_EXECUTION_ROADMAP.md and the phase document for execution order and phase exit gates.
6. Historical sections of IMPLEMENTATION_PLAN.md, which may describe superseded repository states.

An unchecked checklist item means it has not yet been verified against required evidence; it does not prove that no code exists. A checked box is not a substitute for reading its evidence. Never mark work complete because a module, class, document heading or test file exists.

### 0.4 Working agreement

- Work on main; inspect its latest commit before every write. Do not create another development branch.
- Do not delete or overwrite user data, local configuration or secrets.
- Keep live-money trading prohibited in v1.
- Keep MT5 market-data collection read-only until the explicit demo-execution gate.
- Agent 08 is the deterministic risk authority; Agent 07 is the only order submitter after explicit operator authorization.
- The Master Supervisor is advisory and cannot bypass deterministic controls.
- Agent 09 proposes; Agent 10 independently evaluates; the operator approves promotion.
- Preserve point-in-time provenance and leakage-free evaluation.
- Report phase/subsection, source changes, tests, CI, target evidence and blockers for every completed task.
- Never claim completion or percentage without verifiable evidence.

## 1. Product and safety baseline

The project is a local-first multi-agent trading research and demo-execution platform for Windows 11. Version 1 uses MT5 demo only, local Unsloth Desktop/Studio inference, PostgreSQL persistence, a local dashboard and point-in-time evaluation. Consult MASTER_SPECIFICATION.md and KNOWN_ISSUES_AND_DECISIONS.md for binding decisions.

The non-negotiable safety rules are:
- No live-money trading capability in v1.
- No order without a valid, unexpired, single-use Agent 08 approval bound to the exact order payload.
- Agent 07 is the only order submitter.
- Agent 01 and the read-only MT5 API cannot submit or modify orders.
- Missing/stale data, unknown account identity or missing risk approval fails closed.
- No cloud LLM fallback in the trading decision path.
- No agent self-promotion or unattended strategy deployment.

## 2. Architecture and implementation map

Use SYSTEM_ARCHITECTURE.md for component boundaries, AGENTS_SPECIFICATION.md for intended agent behavior, AGENT_IMPLEMENTATION_REFERENCE.md for inspected source entry points, API_AND_EVENT_CONTRACTS.md for service interfaces and DATABASE_SCHEMA_REFERENCE.md for persistence. Always re-open source and call sites before modifying a public contract.

## 3. Development environment and operations

Use OPERATIONS_RUNBOOK.md for verified setup and command procedures. Revalidate commands against current scripts and their `--help` output. Do not assume historical commands remain valid.

## 4. Testing and definition of done

Use TEST_AND_ACCEPTANCE_MATRIX.md for the source/test/evidence mapping and the authorized phase document for its exit criteria. A task is done only when:
- Implementation matches the approved contract.
- Relevant unit, integration, failure, security and regression tests pass.
- Ruff, formatting, strict mypy and applicable dashboard checks pass.
- PostgreSQL migration/integration checks pass when persistence changes.
- The exact commit's CI run is checked and recorded.
- Target-machine evidence is collected where CI cannot prove behavior.
- Relevant phase/checklist documents are updated.
- Safety boundaries remain intact.

## 5. Handoff and status reporting

Start with [DEVELOPER_HANDOFF.md](DEVELOPER_HANDOFF.md). The developer's first report must include the current `main` SHA, clean/dirty state, test/quality baseline, target environment gaps and the first proposed phase task. Do not start broad implementation before this baseline is reported.

Every work report must identify the phase and subsection, checklist IDs, changed files, test results, exact CI run/commit, target evidence, unresolved blockers and next eligible task.
