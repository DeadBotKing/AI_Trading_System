# Phase 05 — Agents 09–10: Research and Independent Evaluation

**Goal:** Establish a leakage-free evaluation loop and controlled research improvement process.  
**Dependencies:** Phases 00–04 for data/forecast contracts; Phase 06 candidate promotion depends on passing this phase.  
**Initial status:** SOURCE EXISTS — reconcile all protocol, orchestration and acceptance requirements.

## Work packages

### 05.1 Agent 10 — Independent tester/backtester
- [ ] Verify chronological walk-forward replay with point-in-time data access.
- [ ] Ensure evaluated agents cannot access future market/news records.
- [ ] Freeze and persist predictions before revealing outcomes.
- [ ] Model spread, commission, swap, slippage and broker contract metadata transparently.
- [ ] Verify trade lifecycle, metrics, sample-size gates and reproducibility.
- [ ] Keep final holdout sealed and inaccessible to Agent 09 and candidate tuning.

### 05.2 Agent 09 — Researcher/teacher
- [ ] Verify research evidence, source provenance and bounded cutoff timestamps.
- [ ] Verify trade post-mortems use only evidence available by the recorded review cutoff.
- [ ] Verify candidate changes are versioned, explainable and isolated from active configuration.
- [ ] Verify Agent 09 cannot promote, deploy or alter production settings.

### 05.3 Candidate evaluation lifecycle
- [ ] Verify Agent 09 proposals are independently evaluated by Agent 10.
- [ ] Bind candidate, configuration, data snapshot and evaluation results immutably.
- [ ] Require operator approval before promotion; preserve rollback/version history.
- [ ] Verify no final-holdout leakage or repeated tuning against the sealed holdout.

## Exit criteria
A reproducible, cost-aware, point-in-time walk-forward report is produced; leakage tests pass; holdout access controls are demonstrated; candidate promotion is human-gated and auditable.

## Safety gate
Agent 09 never self-deploys. Agent 10 evaluates independently. The operator retains final promotion authority.
