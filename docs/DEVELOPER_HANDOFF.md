# Developer Handoff — Start Here

**Repository:** https://github.com/DeadBotKing/AI_Trading_System  
**Canonical branch:** `main`  
**Inspected baseline:** `03d2a91d820ea564d2007c60d8bc42ab6168e0de`  
**Handoff status:** Source and developer documentation package established; product itself is not declared complete.

## Your first 60 minutes

1. Clone the repository and switch to `main`.
2. Read [Developer Build Manual](DEVELOPER_BUILD_MANUAL.md) before editing.
3. Read [Known Issues and Decisions](KNOWN_ISSUES_AND_DECISIONS.md) and [Project Completion Checklist](PROJECT_COMPLETION_CHECKLIST.md).
4. Read [Agent Implementation Reference](AGENT_IMPLEMENTATION_REFERENCE.md), [API/Event Contracts](API_AND_EVENT_CONTRACTS.md) and [Database Schema Reference](DATABASE_SCHEMA_REFERENCE.md).
5. Set up Python and PostgreSQL using [Operations Runbook](OPERATIONS_RUNBOOK.md).
6. Run the full tests and quality commands; compare with [Test and Acceptance Matrix](TEST_AND_ACCEPTANCE_MATRIX.md).
7. Choose one open checklist item, inspect the source and tests, then implement only that scoped item.

## Mandatory reading order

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
11. The focused subsystem specification and source/tests before each change.

## Safety boundary — read before touching MT5

- v1 is demo-only; live-money trading is prohibited.
- MT5 collection is read-only.
- The current forecast/decision cycle does not submit orders.
- Agent 07 is not authorized for activation merely because its source/tests exist.
- Agent 08 remains the independent deterministic risk authority; Agent 07 is the sole order submitter only after the explicit operator gate.
- The Master Supervisor is advisory and has no risk or execution authority.
- Unknown account state, stale data, invalid provenance or missing risk approval must fail closed.

## Current repository verification

At inspected commit `03d2a91d820ea564d2007c60d8bc42ab6168e0de`, GitHub Actions run [52139175204](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52139175204) passed all four jobs:
- Windows quality checks on Python 3.11, 3.12 and 3.13.
- PostgreSQL 17 migration/integration.

This confirms the configured CI checks only. It does not prove MT5 terminal commissioning, Unsloth model quality, Windows installer/update behavior or database restore on the operator's machine.

## First engineering priorities

1. Reconcile the completion checklist against current main and current test evidence.
2. Close target-machine MT5 read-only commissioning and record actual broker symbol/history coverage.
3. Validate Unsloth endpoint/model identity, resource consumption and semantic quality on target hardware.
4. Finish Agent 05/06 out-of-sample acceptance and Agent 08 risk acceptance.
5. Keep Agent 07 execution disabled until explicit approval and all demo acceptance tests pass.
6. Implement and test installer, incremental updater, backup/restore and safe rollback.
7. Update docs, checklist and CI evidence in every material change.

## How to report work

Every task report must state:
- Chapter/subchapter and checklist ID.
- Source files and public contracts changed.
- Tests run and results.
- CI run URL and exact commit.
- Target-machine evidence (or state that it is pending).
- Safety review and unresolved issues.
- Status: implemented, tested, CI verified, target verified, operator approved or released.

Do not report a single project completion percentage unless it is calculated from a reconciled checklist with a defined denominator.
