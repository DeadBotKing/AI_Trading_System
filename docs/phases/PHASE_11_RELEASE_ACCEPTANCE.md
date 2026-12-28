# Phase 11 — End-to-End Integration and v1 Release Acceptance

**Goal:** Demonstrate that the complete v1 system operates safely and reproducibly on the target Windows 11 machine.  
**Dependencies:** All preceding phases and their mandatory exit gates.  
**Initial status:** NOT READY — upstream acceptance and target-machine evidence remain outstanding.

## Work packages

### 11.1 End-to-end demo workflow
- [ ] Run market/news ingestion with timestamp and provenance checks.
- [ ] Run quantitative analysis, forecast and decision proposal.
- [ ] Run deterministic risk approval and demo execution only after explicit activation.
- [ ] Reconcile broker state, internal state, audit events and protective stops.
- [ ] Run post-trade review and independent evaluation without leakage.

### 11.2 Security and resilience
- [ ] Verify live-account rejection and absence of live trading override.
- [ ] Verify loopback binding, authentication, secret handling and least privilege.
- [ ] Exercise model outage, database outage, MT5 disconnect, process restart and uncertain order response.
- [ ] Verify kill switch, safe shutdown, backup restore and rollback.

### 11.3 Release evidence
- [ ] Complete every required checklist item or explicitly classify it as blocked/not-in-v1 with operator approval.
- [ ] Publish exact commit, CI run, tests, target environment and acceptance report.
- [ ] Review known issues and residual risks.
- [ ] Obtain explicit operator release approval.

## Release gate
Do not declare v1 ready until critical safety and point-in-time tests pass, Agent 10 produces reproducible cost-aware metrics, demo-only enforcement is verified, target Windows commissioning succeeds, and restore/rollback procedures are tested.

Backtest and demo results do not prove future profitability. Live-money trading is prohibited in v1.
