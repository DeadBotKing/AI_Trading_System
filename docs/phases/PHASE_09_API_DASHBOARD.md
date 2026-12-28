# Phase 09 — API and Local Dashboard

**Goal:** Deliver a secure local operator interface for status, analysis, audit and approved controls.  
**Dependencies:** Phases 00–08 contracts; dashboard read-only/status surfaces may be developed earlier.

## Work packages

### 09.1 API security and contracts
- [ ] Verify authenticated endpoints, authorization, input validation and audit events.
- [ ] Verify loopback-only binding by default and explicit LAN opt-in policy.
- [ ] Verify CSRF/session protections where applicable and safe error responses.
- [ ] Keep secrets and account identifiers out of logs and UI.

### 09.2 Operator workspace
- [ ] Verify market/news/quant/forecast/decision views show timestamp and provenance.
- [ ] Verify agent health, workflow state, supervisor reviews and audit history.
- [ ] Verify controls are backend-authorized and cannot bypass demo/risk gates.
- [ ] Clearly distinguish proposals, risk approvals and actual broker positions.

### 09.3 Resilience and usability
- [ ] Verify degraded-mode behavior when local model or OpenBot is unavailable.
- [ ] Verify refresh, pagination, stale-data warnings and operator-visible failures.
- [ ] Verify dashboard build/JavaScript checks and API integration tests.

## Exit criteria
Security and API tests pass; target Windows browser acceptance passes; UI states accurately represent backend/broker state; all privileged actions are authorized and audited.
