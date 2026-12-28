# Phase 04 — Agents 05–06: Forecasting and Trading Decisions

**Goal:** Generate calibrated, provenance-bound forecasts and safe trade proposals or abstentions.  
**Dependencies:** Phases 00–03; Phase 05 evaluation protocol must be available before final model/strategy acceptance.  
**Initial status:** IMPLEMENTED COMPONENTS — product-level quality and out-of-sample acceptance remain open.

## Work packages

### 04.1 Agent 05 — Forecasting
- [ ] Audit statistical and local-model forecast paths, schemas and versioning.
- [ ] Verify point-in-time inputs, horizon alignment, price/return units and uncertainty intervals.
- [ ] Verify minimum sample/data-quality gates and deterministic fallback/abstention.
- [ ] Calibrate probabilities/intervals and compare against naive baselines.

### 04.2 Agent 06 — Trading Decision
- [ ] Verify multi-timeframe consensus and aligned forecast horizons.
- [ ] Verify BUY/SELL/HOLD/NO_TRADE semantics and stale/inconsistent input rejection.
- [ ] Verify proposal expiry, entry/SL/TP levels, thesis, invalidation and evidence references.
- [ ] Verify no independent position sizing, risk approval or order submission exists in Agent 06.

### 04.3 Pipeline and operational behavior
- [ ] Verify Agent 05→06 pipeline provenance and immutable persistence.
- [ ] Verify local model failure produces explicit unavailable/abstain behavior where required.
- [ ] Verify repeatability across symbols, timeframes and market regimes.

## Exit criteria
Forecasts are calibrated and compared transparently to naive baselines on leakage-free out-of-sample data; decisions pass stale-input, consistency, expiry and abstention tests; results are reproducible and reviewed.

## Safety gate
Agent 06 only proposes. Agent 08 independently decides risk; Agent 07 alone may submit orders after its separate activation gate.
