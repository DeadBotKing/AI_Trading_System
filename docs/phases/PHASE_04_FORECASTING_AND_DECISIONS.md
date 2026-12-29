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

## Source-level audit record — 2026-12-29

**Audited main baseline:** `aceab5ea2c8a83387587b640010503d51e28b445`.  
**Repository CI evidence:** [run 52481366718](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52481366718), same commit; all four jobs completed successfully: Windows Python 3.11, 3.12 and 3.13 quality checks, plus PostgreSQL migrations/integration. CI job metadata confirms the unit-test, Ruff lint/format and strict mypy steps succeeded; the job metadata does not expose test counts.

### Inspected implementation and test surface
- Agent 05: `baseline.py`, `statistical.py`, `local_model.py`, `calibration.py`, and the forecast persistence/pipeline integration.
- Agent 06: `engine.py`, `scenario_consensus.py`, `proposal.py`, `local_assessment.py`, and the Agent 05→06 pipeline.
- Focused tests inspected: `tests/test_agent_05_06_pipeline.py`, `tests/test_agent_05_calibration.py`, `tests/test_agent_05_statistical.py`, and `tests/test_agent_06_decision.py`.
- Evaluation contract inspected: `docs/BACKTESTING_PROTOCOL.md`.

### Verified source-level behavior
- Technical forecasting is explicitly a four-vote deterministic baseline; its agreement score is not represented as a calibrated probability. Insufficient sample size, missing features, feature warnings, stale or irregular data produce an insufficient-data result.
- Statistical forecasting requires at least 30 closed-bar return observations, UTC timestamps, chronological unique bars, valid positive OHLC values and no forming/future bars. It emits random-walk and drift benchmarks with explicitly uncalibrated Gaussian-approximation intervals.
- Local scenario forecasts use a strict frozen schema, validate scenario probabilities and horizon/instrument/timeframe/as-of identity, and reject warning-bearing, stale or irregular inputs. Their probabilities remain subjective until out-of-sample calibration proves otherwise.
- Calibration evaluation checks homogeneous cohorts, unique as-of timestamps, aligned target timestamps and positive finite outcomes; it reports multiclass Brier, log loss, ECE/reliability bins, MAE/RMSE versus the naive random-walk benchmark, and interval coverage. A reportable sample flag is not proof of model superiority.
- Agent 06 requires exactly M5/M15/H1, one instrument, one UTC as-of timestamp and a consistent feature version. It fails closed for missing, conflicting, stale/invalid or insufficient forecasts. Scenario confirmation is an additional gate; subjective LLM probabilities are not treated as calibrated probabilities.
- Proposal construction applies quote freshness/spread checks, ATR-derived SL/TP and expiry. Agent 06 does not size portfolio risk, issue Agent 08 approval, or submit broker orders. The LLM explainer cannot change the deterministic action and its evidence must match supplied forecast evidence.
- The pipeline re-verifies Agent 02 immutable snapshots and feature reproducibility, aligns horizons, persists technical/scenario/statistical forecasts with source snapshot and feature-set provenance, and writes forecasts/proposal atomically within a savepoint. Model failure prevents partial forecast/proposal persistence.

### Acceptance still open
- Agent 04 news assessments are not yet fused into Agent 05/06; this remains dependent on Phase 03 source permission and assessment-quality gates.
- No source-level or CI evidence demonstrates that the local scenario model or current forecasting strategy beats naive baselines on leakage-free out-of-sample data. Phase 05/Agent 10 evaluation is required; do not promote or describe the current output as profitable.
- Probability calibration, drift monitoring, regime/instrument/horizon robustness and sufficient real out-of-sample sample sizes remain unaccepted.
- Target Unsloth model identity, runtime, latency, resource consumption and Persian/English analytical quality remain operator/target-machine evidence.
- The current pipeline deliberately propagates scenario-model failures and persists no partial forecasts. A future explicit unavailable/abstention result contract may be considered, but it must preserve atomicity and must not silently convert provider faults into directional signals.
- Phase 04 cannot be closed until Phase 03 dependencies and Phase 05 evaluation prerequisites are satisfied and the product-level exit criteria above are evidenced.

**Audit disposition:** source-level implementation and existing automated checks are present; product-level acceptance remains **PARTIAL / BLOCKED BY DEPENDENCIES**. No live trading or order-submission authority is granted by this phase.
