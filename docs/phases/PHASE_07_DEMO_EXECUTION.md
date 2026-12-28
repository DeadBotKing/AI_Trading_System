# Phase 07 — Agent 07: MT5 Demo Execution

**Goal:** Execute only explicitly approved demo orders with robust reconciliation and protective stops.  
**Dependencies:** Phases 00–06 and explicit operator authorization to activate this phase.  
**Initial status:** NOT AUTHORIZED FOR ACTIVATION. Code presence or passing unit tests do not constitute permission to submit orders.

## Work packages

### 07.1 Activation gate
- [ ] Obtain explicit operator approval to begin demo execution commissioning.
- [ ] Verify positively identified demo account and `trade_allowed=true`; otherwise remain read-only.
- [ ] Verify Agent 08 risk acceptance and exact-payload approval integration.
- [ ] Verify kill switch and emergency procedure on target terminal.

### 07.2 Order construction and submission
- [ ] Verify symbol/volume/price precision, filling mode, session, margin and broker stop/freeze constraints.
- [ ] Verify fresh quote, spread/slippage bounds, protective SL and optional TP validation.
- [ ] Verify Agent 07 is the only component with order-submission capability.
- [ ] Verify idempotency and no blind retry after timeout.

### 07.3 Lifecycle and reconciliation
- [ ] Verify CREATED through SUBMITTING/ACCEPTED/PARTIAL/FILLED/REJECTED/UNKNOWN/RECONCILED states.
- [ ] Persist before/after external side effects.
- [ ] Reconcile broker orders/deals/positions after timeout, restart and partial fill.
- [ ] Verify accepted protective stop; invoke documented emergency response if protection is absent.
- [ ] Verify emergency stop blocks new submissions without falsely claiming open positions are closed.

## Exit criteria
All execution tests pass, target demo commissioning is recorded, reconciliation and protective-stop scenarios pass, and the operator explicitly signs off. Live trading remains technically prohibited.

## Hard prohibition
Never activate or test this phase against a live account. Never add a live override.
