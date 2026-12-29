# Developer Handoff — Start Here

**Repository:** https://github.com/DeadBotKing/AI_Trading_System  
**Canonical branch:** `main`  
**Handoff status:** Source and developer documentation package established; product itself is not declared complete.

## Mandatory execution control

The [Phased Execution Roadmap](PHASED_EXECUTION_ROADMAP.md) is the authoritative phase-by-phase work index. Before coding:
1. Read the roadmap and the detailed document for the authorized phase.
2. Confirm dependencies and phase entry criteria.
3. Refresh `main`, inspect current source/tests and reconcile the relevant checklist items.
4. Work only within the authorized phase scope unless the operator explicitly approves a dependency-driven change.
5. Do not advance or mark a phase complete until its exit criteria and evidence are recorded.

Each phase document lives under `docs/phases/` and defines work packages, dependencies, exit criteria and safety gates. The phase index is:
- [Phase 00 — Repository audit](phases/PHASE_00_REPOSITORY_AUDIT.md)
- [Phase 01 — Foundation and persistence](phases/PHASE_01_FOUNDATION_AND_PERSISTENCE.md)
- [Phase 02 — MT5 read-only bridge](phases/PHASE_02_MT5_READ_ONLY_BRIDGE.md)
- [Phase 03 — Agents 01–04](phases/PHASE_03_AGENTS_01_04.md)
- [Phase 04 — Agents 05–06](phases/PHASE_04_FORECASTING_AND_DECISIONS.md)
- [Phase 05 — Agents 09–10](phases/PHASE_05_RESEARCH_AND_EVALUATION.md)
- [Phase 06 — Agent 08 risk](phases/PHASE_06_PORTFOLIO_RISK.md)
- [Phase 07 — Agent 07 demo execution](phases/PHASE_07_DEMO_EXECUTION.md)
- [Phase 08 — Master Supervisor / OpenBot](phases/PHASE_08_SUPERVISOR_OPENBOT.md)
- [Phase 09 — API / dashboard](phases/PHASE_09_API_DASHBOARD.md)
- [Phase 10 — Windows deployment](phases/PHASE_10_WINDOWS_DEPLOYMENT.md)
- [Phase 11 — End-to-end release acceptance](phases/PHASE_11_RELEASE_ACCEPTANCE.md)

## Current phase status

Phase 00 repository audit and Phase 01 core foundation/persistence are source-level complete. Phase 02 source implementation is complete and verified on code baseline `fc76faea8b967058559e853021495a69f3b748dc`; [CI run 52460492119](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52460492119) passed all four jobs. Full Phase 02 closure remains blocked on operator-run Windows 11 MT5 commissioning, exact broker symbol/contract verification, session-calendar evidence and review of the dry-run legacy bar/tick timestamp repair. Read [Phase 02](phases/PHASE_02_MT5_READ_ONLY_BRIDGE.md), [MT5 bridge contract](MT5_READ_ONLY_BRIDGE.md) and [MT5 time policy](MT5_TIME_POLICY.md). Back up PostgreSQL before explicitly applying the legacy repair. Neither source completion nor target acceptance authorizes Agent 07 order submission or live trading.

## Your first 60 minutes

1. Clone the repository and switch to `main`.
2. Read [Developer Build Manual](DEVELOPER_BUILD_MANUAL.md) before editing.
3. Read [Phased Execution Roadmap](PHASED_EXECUTION_ROADMAP.md), [Phase 00](phases/PHASE_00_REPOSITORY_AUDIT.md) and [Phase 01](phases/PHASE_01_FOUNDATION_AND_PERSISTENCE.md).
4. Read [Known Issues and Decisions](KNOWN_ISSUES_AND_DECISIONS.md) and [Project Completion Checklist](PROJECT_COMPLETION_CHECKLIST.md).
5. Read [Agent Implementation Reference](AGENT_IMPLEMENTATION_REFERENCE.md), [API/Event Contracts](API_AND_EVENT_CONTRACTS.md) and [Database Schema Reference](DATABASE_SCHEMA_REFERENCE.md).
6. Set up Python and PostgreSQL using [Operations Runbook](OPERATIONS_RUNBOOK.md).
7. Run the full tests and quality commands; compare with [Test and Acceptance Matrix](TEST_AND_ACCEPTANCE_MATRIX.md).
8. Report the exact baseline commit, test results, open blockers and proposed first phase task before making implementation changes.

## Mandatory technical reading order

1. [Developer Build Manual](DEVELOPER_BUILD_MANUAL.md) — architecture, rules, safety and implementation workflow.
2. [Master Specification](MASTER_SPECIFICATION.md) — approved product scope.
3. [System Architecture](SYSTEM_ARCHITECTURE.md) — boundaries and dependencies.
4. [Agents Specification](AGENTS_SPECIFICATION.md) — responsibilities and contracts.
5. [Agent Implementation Reference](AGENT_IMPLEMENTATION_REFERENCE.md) — actual source entry points and tests.
6. [API and Event Contracts](API_AND_EVENT_CONTRACTS.md) — current HTTP and AG-UI interfaces.
7. [Database Schema Reference](DATABASE_SCHEMA_REFERENCE.md) — persistence map and migrations.
8. [Data and Database](DATA_AND_DATABASE.md), [Trading and Risk](TRADING_AND_RISK.md), [Backtesting Protocol](BACKTESTING_PROTOCOL.md).
9. [Operations Runbook](OPERATIONS_RUNBOOK.md) — local setup and existing commands.
10. [Test and Acceptance Matrix](TEST_AND_ACCEPTANCE_MATRIX.md) and [Project Completion Checklist](PROJECT_COMPLETION_CHECKLIST.md).
11. The focused phase document and subsystem source/tests before each change.

## Safety boundary — read before touching MT5

- v1 is demo-only; live-money trading is prohibited.
- MT5 collection is read-only.
- The current forecast/decision cycle does not submit orders.
- Agent 07 is not authorized for activation merely because its source/tests exist.
- Agent 08 remains the independent deterministic risk authority; Agent 07 is the sole order submitter only after the explicit operator gate.
- The Master Supervisor is advisory and has no risk or execution authority.
- Unknown account state, stale data, invalid provenance or missing risk approval must fail closed.

## Repository verification note

Do not copy an old CI result forward as proof for a newer commit. For every handoff report, fetch the workflow run associated with the exact current commit and report its actual conclusion and jobs. CI confirms configured checks only; it does not prove MT5 terminal commissioning, Unsloth model quality, Windows installer/update behavior or database restore on the operator's machine.

## First engineering priorities

Phase 00 and Phase 01 are source-level complete. Phase 02's source-level MT5 read-only bridge has been audited and hardened; target Windows terminal commissioning remains an operator acceptance gate. The Phase 02 source work is ready for target-PC acceptance; do not claim the phase fully closed until sanitized MT5 doctor output, broker symbol/contract/history evidence, UTC comparison and restart/failure checks are recorded. Remaining product gates include target-machine MT5 commissioning, Unsloth runtime/model quality, Agent 05/06 out-of-sample acceptance, Agent 08 risk acceptance, Agent 07 explicit activation gate, queue claim fencing/heartbeat before concurrent worker activation, installer/updater and backup/restore acceptance.

## How to report work

Every task report must state:
- Phase and subsection IDs plus checklist IDs.
- Source files and public contracts changed.
- Tests run and exact results, including skips/warnings.
- CI run URL and exact commit SHA.
- Target-machine evidence (or state that it is pending).
- Safety review and unresolved issues.
- Status: implemented, tested, CI verified, target verified, operator approved or released.

Do not report a single project completion percentage unless it is calculated from a reconciled checklist with a defined denominator.
