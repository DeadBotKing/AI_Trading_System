# Phase 03 — Agents 01–04: Market and News Intelligence

**Goal:** Produce trustworthy, timestamped market and news context for downstream analysis.  
**Dependencies:** Phases 00–02.  
**Initial status:** PARTIAL — several components and tests exist; complete acceptance and external approvals remain open.

## Work packages

### 03.1 Agent 01 — Market Data Collector
- [ ] Reconcile collector behavior with Phase 02 bridge and append-only ingestion.
- [ ] Verify lifecycle, retry/reconnect, audit events, transaction boundaries and failure isolation.
- [ ] Verify broker-time/UTC provenance, closed-bar policy and maximum history handling.

### 03.2 Agent 02 — Quantitative Analysis
- [ ] Verify point-in-time closed-bar selection and immutable feature snapshots.
- [ ] Verify indicators/features including Ichimoku, warm-up, missing data and numerical edge cases.
- [ ] Verify trend, volatility, market structure and regime outputs are explainable and versioned.
- [ ] Verify sample-size/data-quality gates and reproducibility.

### 03.3 Agent 03 — News Collector
- [ ] Verify source registry, HTTPS/host allowlists, bounded payloads, safe redirects and parser hardening.
- [ ] Verify publication/ingestion provenance, stable identity, revisions, rate limits, retries and audit.
- [ ] Review each source's current terms, automation permission, rate limits and operator approval.
- [ ] Keep sources requiring manual access manual-only unless approved.

### 03.4 Agent 04 — News Intelligence
- [ ] Verify Unsloth local provider health, model identity, response limits and schema validation.
- [ ] Verify evidence spans, taxonomy, uncertainty/confidence semantics and abstention behavior.
- [ ] Verify immutable assessments, provenance and source-reliability calibration policy.
- [ ] Validate Persian/English quality and instrument alias mapping on target hardware.

## Exit criteria
All Agent 01–04 checklist items are reconciled; unit/integration/fault tests pass; news-source permissions are recorded; local-model quality and runtime are measured on target hardware; downstream contracts are stable.

## External blockers
News-source terms/permissions and Unsloth model/runtime quality cannot be proven by CI alone.
