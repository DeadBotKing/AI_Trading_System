# Phase 00 — Repository Audit and Execution Baseline

**Goal:** Establish a trustworthy starting point before feature work.  
**Dependencies:** None.  
**Initial status:** IN PROGRESS — checklist and source baseline require reconciliation.

## Work packages

### 00.1 Repository and branch integrity
- [ ] Refresh `main`; record exact HEAD SHA and working-tree state.
- [ ] Confirm no active development work is being split across branches.
- [ ] Inventory top-level source, tests, migrations, scripts, docs and CI workflows.
- [ ] Identify generated files, secrets risk and ignored local artifacts; never expose or commit secrets.

### 00.2 Documentation reconciliation
- [ ] Compare README, master specification, architecture, implementation plan, roadmap and handoff docs.
- [ ] Identify historical/stale statements and record corrections without erasing historical evidence.
- [ ] Reconcile `PROJECT_COMPLETION_CHECKLIST.md` task-by-task against current source/tests.
- [ ] Reconcile known issues and decisions with current implementation and operator decisions.

### 00.3 Reproducible baseline
- [ ] Verify supported Python versions, dependency installation and PostgreSQL migration path.
- [ ] Run unit tests, Ruff lint/format, strict mypy, dashboard checks and PostgreSQL integration.
- [ ] Record exact test counts, skips, warnings, CI run URL and commit SHA.
- [ ] Record target Windows 11 hardware/runtime facts separately from CI evidence.

### 00.4 Product and safety baseline
- [ ] Confirm v1 instruments and broker symbol discovery policy.
- [ ] Confirm demo-only prohibition and MT5 read-only boundary.
- [ ] Confirm Unsloth local inference, no cloud fallback, PostgreSQL-only queue baseline and CPU-first policy.
- [ ] Confirm Agent 08/07 authority separation and Agent 09/10 promotion gates.
- [ ] Record all unresolved operator decisions; do not infer approval.

## Exit criteria
- Current `main` SHA and repository inventory recorded.
- Checklist reconciled against source, tests and available target evidence.
- CI baseline is green or each failure is documented and triaged.
- Contradictions and blockers are recorded with owners/next actions.
- No safety decision has been weakened to obtain a passing test.

## Evidence to record
Commit SHA; workflow run; test/lint/type-check results; checklist diff; target environment report; issue/blocker references.

## Relevant documents
`DEVELOPER_HANDOFF.md`, `DEVELOPER_BUILD_MANUAL.md`, `PROJECT_COMPLETION_CHECKLIST.md`, `KNOWN_ISSUES_AND_DECISIONS.md`, `TEST_AND_ACCEPTANCE_MATRIX.md`.
