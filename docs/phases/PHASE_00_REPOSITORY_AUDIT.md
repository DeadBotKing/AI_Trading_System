# Phase 00 — Repository Audit and Execution Baseline

**Goal:** Establish a trustworthy starting point before feature work.  
**Dependencies:** None.  
**Status:** VERIFIED COMPLETE — repository audit baseline. Product/target acceptance remains open and is tracked in the checklist.

## Work packages

### 00.1 Repository and branch integrity — VERIFIED
- [x] Refresh main; record exact code-baseline SHA: 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5.
- [x] Confirm main is the default branch and no non-main branch contains commits ahead of it.
- [x] Inventory source, tests, migrations, scripts, docs and CI workflow.
- [~] Identify stale branch refs and obsolete draft PR. Three non-archive branches and four archival refs remain; draft PR #2 targets a stale docs branch. No unique commits were found, but refs/PR were not deleted.
- [~] Review secrets exposure controls. .env.example contains placeholders and .gitignore excludes local secrets; a full secret-history scan remains outstanding.
- [!] Configure branch protection/required checks and resolve public-repository license policy; branch metadata reports main.protected=false, and the available integration cannot configure these settings.

### 00.2 Documentation reconciliation — VERIFIED AT BASELINE
- [x] Compare README, master specification, architecture, implementation plan, roadmap and handoff docs.
- [x] Correct the current Master Specification's stale Ollama-candidate row to the approved Unsloth Desktop/Studio runtime and no-cloud-fallback decision.
- [x] Preserve historical Ollama notes in IMPLEMENTATION_PLAN.md and add superseding decision B.83.
- [x] Reconcile task statuses for Agents 05–10, Supervisor, dashboard, CI and Windows/backup areas against source/test inventory; distinguish implemented, partial, absent and blocked tasks.
- [x] Reconcile the Known Issues register with current main SHA, open PR/branch state, target blockers and governance findings.
- [x] Add PHASE_00_AUDIT_REPORT.md as the detailed evidence record.

### 00.3 Reproducible baseline — CI VERIFIED
- [x] Verify Python support and dependency declaration: Python >=3.11,<3.14; CI matrix 3.11/3.12/3.13.
- [x] Verify PostgreSQL migration path and inspect all ten migration revision links; one linear Alembic head ends at 0010_news_assessment_immutable.
- [x] Verify CI steps for pytest, Ruff lint/format, strict mypy, dashboard JavaScript and PostgreSQL 17 migration/integration.
- [x] Verify successful baseline CI run 52392646352: all four jobs succeeded on code baseline 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5.\n- [~] Final docs/workflow commit 84e563b6cb9429ef66f3772c3d795c42fbf5a422 has run 52395198399 pending; do not call it green until its jobs complete.
- [x] Record latest available test counts from code-equivalent CI run 52128938700: Windows 3.11/3.12/3.13 each 475 passed, 16 skipped; PostgreSQL 16 passed.
- [!] Record per-job test counts for run 52392646352; GitHub run metadata did not expose log output/counts. Do not infer counts.
- [!] Record target Windows 11/MT5/Unsloth environment evidence; cannot be proven by CI.

### 00.4 Product and safety baseline — VERIFIED
- [x] Confirm v1 instruments: EURUSD, XAUUSD, BTCUSD; broker aliases must be discovered.
- [x] Confirm demo-only prohibition and MT5 read-only data boundary.
- [x] Confirm Unsloth local inference, no cloud fallback, PostgreSQL-only queue baseline and CPU-first policy.
- [x] Confirm Agent 08/07 authority separation and Agent 09/10 candidate-promotion gates.
- [x] Record unresolved target, permission, performance and release decisions in the audit report and Known Issues register.

## Exit criteria — met for Phase 00 audit scope
- [x] Current main code SHA and repository inventory recorded.
- [x] All remaining task statuses reconciled against available source/test/CI evidence; partial, absent and target-blocked features remain explicitly classified.
- [x] CI baseline is green; unavailable exact counts and target-only evidence are explicitly identified rather than guessed.
- [x] Contradictions and blockers are recorded with required owner actions.
- [x] No safety decision has been weakened to obtain a passing test.

## Evidence
- [Phase 00 Audit Report](../PHASE_00_AUDIT_REPORT.md)
- [Project Completion Checklist](../PROJECT_COMPLETION_CHECKLIST.md)
- [Known Issues and Decisions](../KNOWN_ISSUES_AND_DECISIONS.md)
- CI run 52392646352: https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52392646352
- Code test-count run 52128938700: https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52128938700

## Boundary
Phase 00 establishes an auditable baseline. It does not claim that Agents 05–10, the Supervisor, dashboard, target MT5, local model, installer, backup/restore or v1 release are complete. No live-money trading is authorized.
