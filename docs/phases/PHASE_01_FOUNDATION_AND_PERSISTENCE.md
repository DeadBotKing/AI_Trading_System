# Phase 01 — Core Foundation and Persistence

**Goal:** Provide the typed, secure, auditable foundation used by all agents.  
**Dependencies:** Phase 00 baseline.  
**Initial status:** IMPLEMENTED BASELINE — current-head audit and acceptance reconciliation required.

## Work packages

### 01.1 Runtime and configuration
- [ ] Verify supported Python 3.11–3.13 environment and reproducible dependency installation.
- [ ] Validate typed settings, safe defaults, secret handling and startup diagnostics.
- [ ] Verify structured logging, correlation IDs, health and error contracts.

### 01.2 Domain contracts and workflow safety
- [ ] Audit versioned Pydantic contracts and UTC/time provenance validation.
- [ ] Verify persisted workflow/FSM transitions, idempotency, timeout, retry and cancellation behavior.
- [ ] Verify fail-closed behavior for missing, stale, malformed or contradictory inputs.

### 01.3 PostgreSQL and migrations
- [ ] Verify SQLAlchemy models, Alembic chain and clean-database upgrade.
- [ ] Verify repositories, unit-of-work boundaries and transaction ownership.
- [ ] Verify durable jobs/queue and in-process scheduler behavior without Redis.
- [ ] Verify append-only audit, immutable snapshots/revisions and concurrency/rollback behavior.

### 01.4 Point-in-time data foundation
- [ ] Verify as-of queries, availability timestamps, snapshot manifests and content hashes.
- [ ] Verify no latest-record shortcut can leak future data into historical consumers.
- [ ] Verify data quality flags, duplicate handling and deterministic replay.

## Exit criteria
Clean installation and migration pass; core unit/PostgreSQL integration tests pass; safety, append-only and point-in-time invariants are evidenced; runbook matches actual commands.

## Required evidence
Migration head; test/CI run; relevant source/tests; database rollback/concurrency evidence; updated schema/API references.

## Safety gate
No broker order submission or live-account capability belongs in this phase.
