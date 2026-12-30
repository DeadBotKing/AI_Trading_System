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
- [~] Verify Unsloth local provider health, model identity, response limits and schema validation. **Target evidence added 2026-12-30:** local Qwen API health/model discovery, strict JSON and schema checks passed; model/runtime acceptance remains open.
- [~] Verify evidence spans, taxonomy, uncertainty/confidence semantics and abstention behavior. **Target prompt tests added 2026-12-30:** controlled macroeconomic reasoning, consistency and abstention cases passed; real article evidence fidelity and independent scoring remain untested.
- [~] Verify immutable assessments, provenance and source-reliability calibration policy. **Open:** no target-model evidence yet proves confidence calibration or real-source reliability calibration.
- [~] Validate Persian/English quality and instrument alias mapping on target hardware. **Target evidence added 2026-12-30:** one equivalent Persian/English macro scenario produced matching USD/EURUSD/XAUUSD biases; broad language coverage and canonical broker-alias mapping remain open.

## Exit criteria
All Agent 01–04 checklist items are reconciled; unit/integration/fault tests pass; news-source permissions are recorded; local-model quality and runtime are measured on target hardware; downstream contracts are stable.

## External blockers
News-source terms/permissions and Unsloth model/runtime quality cannot be proven by CI alone.


## Target local-model evaluation record — 2026-12-30

See [Local Model Evaluation Record](../LOCAL_MODEL_EVALUATION_2026-12-30.md) for the operator-run Qwen2.5-Coder-14B Q4_K_M results, test-by-test disposition, latency/resource measurements and the Chronos-3 Small download status.

**Disposition:** Agent 04 local serving and several controlled reasoning/JSON/abstention/bilingual checks are demonstrated. Qwen's measured 2.69 tokens/s and 8.20 GB peak private memory constrain use to controlled offline experimentation on the tested desktop. Confidence calibration, broad real-news quality, real Agent 03 article evidence, canonical instrument alias mapping, source permissions and sustained runtime acceptance remain open. Phase 03 remains **PARTIAL**.
