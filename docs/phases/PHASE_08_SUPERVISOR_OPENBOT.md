# Phase 08 — Master Supervisor and OpenBot Integration

**Goal:** Provide cross-agent advisory supervision and an operator-facing local agent workspace without moving trading authority out of the core application.  
**Dependencies:** Phases 00–07 for stable agent, evaluation, risk and execution contracts; non-execution workspace work may proceed earlier if isolated.  
**Initial status:** PARTIAL/RECONCILIATION REQUIRED.

## Work packages

### 08.1 Supervisor review lifecycle
- [ ] Verify pre-trade, post-trade and self-review records are immutable and linked.
- [ ] Verify fault taxonomy, evidence citations, confidence/uncertainty and review cutoffs.
- [ ] Verify research is bounded, source-attributed and reproducible.
- [ ] Verify post-trade reviews cannot access information later than their recorded cutoff.

### 08.2 Teaching and recommendations
- [ ] Verify teaching briefs are versioned and addressed to relevant agents.
- [ ] Verify recommendations are proposals only and require operator approval.
- [ ] Verify Agent 09/10 handoff and independent candidate scoring.

### 08.3 OpenBot / AG-UI
- [ ] Connect repository-owned agent services through documented AG-UI adapters.
- [ ] Keep persisted FSM and core services authoritative.
- [ ] Verify OpenBot outage does not stop market data, risk checks or backtesting.
- [ ] Verify no workspace action can bypass Agent 08 or Agent 07 boundaries.

## Exit criteria
Supervisor records and teaching outputs are auditable; all recommendations remain human-gated; OpenBot integration is optional and cannot bypass core safety controls.
