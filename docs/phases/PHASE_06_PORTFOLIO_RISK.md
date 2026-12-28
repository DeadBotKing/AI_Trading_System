# Phase 06 — Agent 08: Deterministic Portfolio Risk

**Goal:** Independently approve, size, reject or block proposals using deterministic broker-aware risk controls.  
**Dependencies:** Phases 00–05; Phase 02 broker metadata; Phase 04 proposal contract.  
**Initial status:** SOURCE EXISTS — target acceptance and formal risk gate remain open.

## Work packages

### 06.1 Account and portfolio state
- [ ] Verify account identity, equity/balance snapshots and complete positions/pending-order inputs.
- [ ] Verify persisted daily opening-equity baseline; missing baseline fails closed and cannot reset on restart.
- [ ] Verify exposure, concentration, correlated-instrument policy and concurrent-position limits.

### 06.2 Sizing and limits
- [ ] Verify monetary stop-risk using broker tick size/value, contract size, conversion and volume constraints.
- [ ] Verify per-trade risk, total open risk, daily loss, drawdown and minimum reward/risk limits against approved settings.
- [ ] Verify stale/missing contract metadata and uncertain account state cause rejection.

### 06.3 Approval and emergency controls
- [ ] Verify exact-payload hash binding, expiry, single-use token and atomic consumption.
- [ ] Verify kill switch, disable-new-entries and audit behavior.
- [ ] Verify pending orders are included or conservatively block new entries until modeled.

## Exit criteria
All deterministic calculations have boundary/property tests; PostgreSQL persistence/concurrency tests pass; target demo-account risk scenarios pass; operator formally approves the risk milestone.

## Safety gate
No LLM may calculate final size or authorize its own order. Agent 08 is the sole risk authority; the Master Supervisor cannot override it.
