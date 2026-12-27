# Project Completion Checklist — AI Trading System

**File:** `docs/PROJECT_COMPLETION_CHECKLIST.md`  
**Purpose:** Detailed, persistent execution checklist for the complete product.  
**Tracking branch:** `main` only. Do not create a development branch for checklist maintenance or implementation.  
**Last reconciled against repository:** 2026-12-27 (commit `62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3`, CI run `52128938700`)  
**Baseline commit:** `a6beafe11f3bd40bb2e132d348857af7a62e87df`  
**Overall completion:** Not recalculated in this document. The previously quoted ~40% is an older engineering estimate, not a verified measurement.

> [!IMPORTANT]
> An unchecked item means **not yet reconciled with implementation evidence**. It does not automatically mean that no code exists. Mark an item complete only after checking the relevant implementation, tests, documentation and (where applicable) target-machine acceptance evidence. CI success alone does not prove real MT5 commissioning, local-model quality, or end-to-end product readiness.

## Status and evidence rules

Use one status per task:
- `[ ] NOT AUDITED` — implementation status has not yet been checked against evidence.
- `[~] IN PROGRESS` — implementation or validation is underway.
- `[x] VERIFIED COMPLETE` — code/configuration exists and the required tests or operator acceptance evidence pass.
- `[!] BLOCKED` — blocked by a documented dependency, decision, external permission or environment.
- `[-] NOT IN V1` — explicitly excluded by an approved product decision.

For each completed task, record:
1. Evidence path(s) in the repository.
2. Relevant automated test(s) and latest successful CI run, if applicable.
3. Operator/target-machine evidence when CI cannot validate the real environment.
4. Any limitations or deferred cases.

Do not change a task to complete merely because its heading or design is documented. Preserve append-only historical records and do not weaken safety gates to make a task pass.

## Repository-wide execution rules

- [x] Use `main` as the single active development branch; inspect its latest head before every write.
- [x] Do not create additional development branches.
- [x] Keep the v1 system demo-only; no live trading authorization.
- [x] Keep MT5 data collection read-only until the separately approved demo-execution milestone and its explicit gate.
- [x] Keep order execution behind independent risk approval, operator authorization and emergency-stop controls.
- [ ] Reconcile each checklist item against code, tests and acceptance documents.
- [ ] Keep this checklist updated in the same commit as material scope/status changes.
- [ ] Record all approved changes to scope, assumptions and acceptance thresholds; do not silently convert recommendations into requirements.

## 1. Agents 01–04 — completion and acceptance

### 1.1 Agent 01 — Market Data Collector
- [~] Audit MT5 connection lifecycle and terminal discovery.
- [x] Audit account-mode and demo-identity verification.
- [x] Audit broker symbol discovery and contract metadata.
- [x] Audit Bid/Ask, ticks, OHLC bars, spread and available volume fields.
- [~] Audit supported timeframe coverage and broker availability handling.
- [~] Audit maximum available history retrieval and pagination/limits.
- [x] Audit source time, receive time, broker time and UTC provenance.
- [x] Audit duplicate, gap, stale, malformed and out-of-order data handling.
- [x] Audit append-only bar revisions and correction handling.
- [x] Audit fetch-all-before-persist behavior and no-partial-persistence guarantees.
- [x] Audit transaction boundaries; broker/network calls must not run inside caller-owned DB transactions.
- [ ] Audit reconnect, timeout, retry and terminal-shutdown behavior.
- [x] Audit metrics, structured logs and durable collection-run audit records.
- [~] Run unit, integration, failure/restart and concurrency acceptance tests.


**Verified/partial evidence — 2026-12-27 (commit `a648cb0`, CI run [52075033569](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52075033569)):**
- Verified demo identity/account-mode checks, read-only quote/OHLC contracts, tick-volume/spread fields, winter/summer broker-time normalization and DST gap/fold rejection.
- Verified bounded terminal-history retrieval, live-candle exclusion, closed-bar append-only revisions, duplicate/gap/stale/malformed-data handling, and fetch-all-before-persist/transaction-boundary behavior.
- Added `_validate_history_batch` at both fetch and persistence boundaries. It rejects mismatched broker symbol metadata, mismatched batch instrument/timeframe, mismatched bar identities, invalid limits, non-UTC timestamps, future-open-vs-availability timestamps, and non-chronological/duplicate rows before any DB write.
- New tests: metadata-symbol mismatch, batch-envelope mismatch and bar-identity mismatch with zero database writes. Existing Agent 01 tests cover fetch failure/no partial persistence and pre-existing transaction fail-fast.
- CI: each Windows Python version (3.11/3.12/3.13) completed **405 passed, 9 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. Dedicated PostgreSQL migrations/integration passed.
- Broker contract metadata now has append-only observation history via Migration `0008_instrument_contract_history`, with canonical SHA-256 for new observations and `get_instrument_contract_as_of` for point-in-time retrieval. Repeated identical metadata does not create a new revision; changed metadata requires a strictly later UTC observation time.
- PostgreSQL migration/append-only integration passed. CI run [52076077031](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076077031), commit `4647d7fa21503861ba221eeb3e21e1cd983cf795`: each Windows Python version completed **407 passed, 10 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed.
- MT5 client lifecycle is covered for idempotent repeated `connect()`, identity revalidation on reads, invalidation of the connected state after read/guard failure, retryable shutdown failure, cleanup after a false/exceptional initialization result, and preservation of the original Demo safety exception when cleanup also fails.
- Context-manager cleanup failures are attached as notes to the primary operation exception instead of masking it.
- CI run [52076817854](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076817854), commit `36b0cc88ffafe32cd42fb4f200a3c69012fcebc6`: each Windows Python version completed **412 passed, 10 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. PostgreSQL migration/integration passed.
- Added direct persistence-boundary tests for reversed bar order, duplicate bar timestamps, non-UTC bar timestamps and a returned history limit that differs from the caller request. Each malformed batch is rejected before any instrument or market-record row is written.
- CI run [52077202781](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52077202781), commit `e58340c61771af7b469fe014e3df5b194b461f65`: each Windows Python version completed **416 passed, 10 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. PostgreSQL migration/integration passed.
- Agent 01 now emits structured start/failure/staged events with a per-run `collection_run_id`, requested symbols/timeframes, max-bars limit, elapsed time and aggregate ingestion metrics. Each returned `HistoryIngestionReport` carries the shared run ID and UTC start/finish/duration fields.
- Successful collection is explicitly logged as `market_data_collection_staged`, not committed/completed, because the caller owns the outer transaction. Fetch and persistence failures log the run ID and failure phase.
- All symbol/timeframe fetches still finish before persistence. Multi-pair persistence now runs in one SQLAlchemy savepoint; a failure in a later pair rolls back all earlier pair writes while leaving the caller's outer transaction available for its own decision. A dedicated test forces the second pair to fail and verifies zero instrument, contract-revision and market-record rows even if the caller commits afterward.
- CI run [52078304282](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52078304282), commit `3bb34b813fea4b97f920714c8414912cbf80244b`: each Windows Python version completed **417 passed, 10 skipped**; Ruff, strict mypy and dashboard JavaScript passed. PostgreSQL migration/integration passed.
- Collection-run audit is now durable in the existing `audit_events` ledger: `started` is committed before broker I/O; fetch/persist/staged-audit failures append safe `failed` events; successful staging is distinct from the caller's final `committed`/`rolled_back` outcome. Independent SQLAlchemy sessions preserve audit records even when the market-data transaction rolls back.
- Migration `0009_audit_append_only` installs a PostgreSQL trigger rejecting UPDATE/DELETE on `audit_events`. Tests cover start-audit fail-closed behavior, fetch and persistence failures, successful commit/rollback, staged-audit failure followed by caller commit/rollback, and a real PostgreSQL independent-session rollback.
- CI run [52080895839](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52080895839), commit `e96144a4ad6f12d2ce8a428336c824eec2ecf53d`: each Windows Python version completed **425 passed, 12 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. PostgreSQL migration/integration completed **12 passed**.

**Still open in 1.1:** target-terminal path discovery and actual broker reconnect/restart commissioning; full broker/timeframe availability and whether bounded history requires paging on the actual Alpari terminal; and real-terminal failure/restart acceptance. The audit ledger and caller outcome lifecycle are implemented and CI-verified, but CI uses mocked MT5 and does not commission the user's real terminal. The new `instrument_contract_revisions` table is the authoritative append-only observation history; `Instrument.contract_spec` remains a mutable current snapshot for compatibility. Legacy instruments are backfilled at migration time only (not retroactively at their original `effective_from_utc`), and their pre-migration contract-change history cannot be reconstructed.
### 1.2 Agent 02 — Quantitative Analysis
- [x] Audit point-in-time input selection and closed-bar policy.
- [x] Audit immutable dataset snapshots and content-hash verification.
- [x] Audit feature calculations and their warm-up/missing-data behavior.
- [x] Audit trend, volatility and market-regime classification.
- [x] Audit support/resistance and price-structure features.
- [x] Audit indicator calculations, parameters and numerical edge cases.
- [x] Audit feature schema/versioning and reproducibility.
- [x] Audit idempotent persistence and uniqueness-race recovery.
- [x] Audit rollback/restart behavior and append-only guarantees.
- [x] Audit sample-size and data-quality gates.
- [x] Audit report generation and explainability of calculated outputs.
- [x] Run unit, point-in-time, PostgreSQL, rollback and concurrency tests.

### Verified evidence — 2026-12-27
- `QuantAnalysisService` uses point-in-time market records and enforces nominal candle close time before feature calculation. A forming bar is excluded before quality-flag rejection, so a not-yet-closed bar cannot poison an otherwise valid as-of analysis.
- Observed availability mode selects only revisions available by `as_of_utc`; explicit `bar_close_replay` mode uses its configured replay delay. Replay delay is normalized to `0.0` in observed-mode snapshot identity because it does not affect observed-mode selection.
- Agent 02 uses the shared `market_record_snapshot_member` manifest contract under query-spec `manifest_version=market-member-v1`. The query spec is versioned so the new manifest identity cannot collide with pre-versioned immutable snapshots.
- Agent 06 revalidation passes the snapshot's manifest version back into Agent 02. Pre-versioned Agent 02 snapshots retain a compatibility path that reproduces their old colon-delimited manifest and original replay-delay query spec; unsupported manifest versions fail closed.
- Snapshot integrity tests detect query/member mutation and reject changed members for an existing identity. PostgreSQL coverage verifies append-only feature/snapshot behavior and concurrent Agent 02 feature persistence remains idempotent.
- Tests cover point-in-time closed-bar selection, late revisions, explicit replay, forming quality-flagged bars, canonical manifest identity, legacy snapshot replay, rollback recovery and PostgreSQL concurrency.
- Support/resistance and regime tests cover a rising series (uptrend), falling series (downtrend), flat series (range/transition), the 20-bar support/resistance window and clean/no-gap status. Indicator tests cover Wilder ATR/ADX, RSI, MACD/EMA warm-up, Ichimoku's exact 78-bar first visible cloud, Chikou prior-range comparison and future-data independence.
- Forecast safety is downstream by design: Agent 05 requires at least 78 samples and fails closed on feature warnings; its local forecaster rejects warm-up, stale and irregular-cadence data. A gap-only candidate remains explicit model uncertainty because the system does not yet have an authoritative exchange-session calendar.
- The quantitative report now uses `FEATURE_VERSION` dynamically and explains Ichimoku cloud/Tenkan-Kijun/Chikou alignment, confirmed swing structure, breakout/fakeout candidates, ADX strength and data-quality warnings.
- CI run [52082340271](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52082340271), commit `4559ae202e3df6988910a3c82a2d9af6917610ec`: each Windows Python version completed **428 passed, 13 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. PostgreSQL migrations/integration completed **13 passed**.

**Status: VERIFIED COMPLETE — 2026-12-27.** Agent 02's point-in-time selection, feature math, snapshot integrity, persistence, downstream safety gates and report explainability are covered by unit and PostgreSQL CI. The 78-sample directional forecast threshold belongs to Agent 05; Agent 02 retains explicit warm-up warnings rather than silently fabricating missing indicators.
### 1.3 Agent 03 — News Collector
- [!] Finalize approved news-source allowlist and each provider's terms/rate limits. **BLOCKED:** the repository contains a reviewed starter list of official feeds, but operator approval of each provider's current terms, rate limits and production use has not yet been recorded.
- [x] Implement/verify provider adapters behind a common interface. The shared bounded HTTPS fetch boundary and injectable fetcher provide the common RSS/Atom provider contract; provider-specific API adapters are outside the current RSS-only V1 source set.
- [x] Audit RSS/Atom parsing and malformed-feed isolation. RSS 2.0 and Atom paths, alternate-link selection, malformed-feed isolation, DTD rejection and UTF-16/32 rejection are covered.
- [x] Audit canonical article identity and duplicate detection. Stable GUID/ID or absolute HTTPS link is required; title-only fallback, missing identity and duplicate identities fail closed.
- [x] Audit article revision/correction sequencing and content hashes. V2 content hashes include source provenance; revision sequencing, out-of-order rejection, concurrent collision recovery and PostgreSQL append-only protection are tested.
- [x] Audit publication time, retrieval time, timezone and provenance. UTC-aware publication/ingestion times and immutable source-context provenance are validated and hashed.
- [x] Audit URL normalization and safe scheme/host validation. HTTPS-only URLs, exact host allowlists, credential/fragment rejection and redirect-host checks are enforced.
- [x] Audit batch fetch-before-persist and DB transaction boundaries. All network fetch/parse work precedes persistence; caller-owned transaction outcomes are durably audited independently.
- [x] Audit transient retry, retry exhaustion and source-level isolation; unexpected fetch/parse failures are also audited and propagated. Retry-After is never shortened; waits above the 60-second inline budget are deferred without an early retry.
- [x] Audit restart idempotency and concurrent revision collisions, including PostgreSQL contention coverage. Restart replay is idempotent and PostgreSQL concurrent corrections preserve distinct append-only revisions.
- [x] Audit source health, rate limiting, logs and ingestion history. Per-source health is derived from durable lifecycle events; the strictest interval is applied across feeds sharing a host within one runner instance.
- [x] Run parser, provider, failure, restart and PostgreSQL concurrency tests. CI run [52124787867](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52124787867): each Windows Python version completed 467 passed / 15 skipped; PostgreSQL integration completed 15 passed; Ruff lint/format, strict mypy and dashboard JavaScript checks passed.

**Current audit evidence:** `app/agents/agent_03_news_collector/{rss.py,service.py,runner.py,health.py,registry.py}`, `config/news_sources.toml`, `tests/test_agents_m4.py`, `tests/test_agent_03_runner_fault_isolation.py` and the Agent 03 PostgreSQL revision-contention test in `tests/test_postgres_migrations.py`. The Atom parser now selects only `rel=alternate` links (preferring HTML/XHTML) and does not mistake `rel=self` or `rel=enclosure` for the article URL; focused regressions cover self-before-alternate, media-type preference and self-only entries. The XML parser also rejects UTF-16/32 payloads before its byte-level DTD/entity declaration scan, closing an encoding-based bypass; a UTF-16 DTD regression is included. Per-host rate limiting now uses the strictest configured interval across all enabled feeds sharing that host, with a deterministic regression test. Long Retry-After/backoff delays are deferred to a later scheduled run rather than shortened and retried early; a regression test verifies that other feeds continue. The first CI run exposed a missing loop exit after deferral; the runner now breaks immediately after recording the deferred source, and the same regression asserts exactly one attempt. The CI Ruff lint and format scopes now explicitly include tests/test_agent_03_runner_fault_isolation.py, so the new runner regressions are checked rather than merely executed by pytest. The first full run caught import-order and bytes-fixture lint findings in that module; the bytes fixture was corrected, and a follow-up Ruff run exposed the remaining isort grouping preference (the repository groups pytest and app imports together), which is now corrected as well. The next Ruff format pass identified two function-spacing inconsistencies in the test module; both have been normalized. CI validation is complete in run [52124787867](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52124787867). Recent hardening also covers Session reuse, staged-audit failure, implicit rollback on Session close, stable article identity and safe auditing of unexpected fetch/parse failures. See Implementation Plan B.56. Code-level tasks are CI-verified. Operator approval of the source allowlist and current provider terms/rate limits remains a separate external gate. The host limiter is runner-instance scoped, not distributed across multiple collector processes.

### 1.4 Agent 04 — News Intelligence
- [~] Finalize the model-provider interface and local inference contract. The provider-neutral loopback adapter, strict response-size bound and configuration validation are implemented and CI-verified; target-runtime health, quality and latency validation remain open.
- [x] Enforce database-level append-only protection for news_assessments. Migration 0010 follows the existing 0009_audit_append_only head, adds the PostgreSQL UPDATE/DELETE trigger and composite cache-lookup index, and is reflected in SQLAlchemy metadata. CI run [52126833955](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52126833955) verified the single migration chain, schema/index creation and 16 PostgreSQL integration tests, including both rejected mutation operations.
- [x] Audit persisted article content integrity before any cache reuse. Article content hashes are verified before cache lookup; cached analyzed results also require non-empty evidence spans that match the exact stored summary. Hash-mismatch, cache-recheck and corrupted-cache regressions pass.
- [x] Audit evidence extraction and traceability to source revisions. Evidence spans must be non-empty and exact substrings of the persisted article; empty or fabricated evidence produces explicit abstention. Fresh-response and cached-response paths are both covered.
- [~] Audit sentiment, event type, affected instruments and impact direction. Schema v1.1 uses controlled sentiment/direction values and a bounded event taxonomy; the provider-facing schema is separated from persisted provenance. The first run completed 475 unit tests and 16 skips with PostgreSQL 16/16 green; Ruff format identified one assertion-wrap difference, now corrected. extracted symbols are ticker-safe, case-preserving and deduplicated. Canonical resolution against the configured instrument universe/broker aliases remains open.
- [ ] Resolve extracted symbols against the canonical instrument universe and broker-symbol aliases.
- [~] Audit relevance, materiality, confidence and uncertainty fields. Schema v1.1 requires relevance and materiality; confidence is derived as 1 - uncertainty and semantic_scores_calibrated is forced false. Historical calibration and acceptance thresholds remain open. Provider-supplied confidence and calibration flags are ignored/overridden; persisted schema 1.1 rejects inconsistent confidence or calibrated claims. CI run 52128938700 verified the expanded 475-test suite, Ruff and strict mypy.
- [x] Audit short-/medium-/long-horizon impact representation. The schema accepts only immediate, intraday, short_term, medium_term, long_term or unknown, with documented alias normalization.
- [x] Audit structured output schema and invalid-output rejection. The model-facing schema contains only semantic fields; article identity, model version, assessment time and source provenance are injected by the analyzer. Pydantic validation rejects invalid taxonomy/sentiment/direction/probability shapes and records an explicit abstention.
- [x] Audit abstention behavior when evidence/model is unavailable. Tests cover missing/fabricated evidence, invalid model output and unavailable local model; unavailable/invalid results are not treated as analyzed cache hits.
- [x] Audit transient failure retry and cache eligibility rules. Transient local-model failures remain retryable and are not cached as permanent analysis; only analyzed evidence-backed results and explicit llm_disabled abstentions are cacheable.
- [x] Audit deterministic caching, model/version provenance and audit records. Cache identity is article revision + model version + immutable source-metadata hash; invalid evidence is recomputed. PostgreSQL concurrency coverage confirms one model call and one persisted assessment for concurrent requests.
- [x] Audit concurrent assessment serialization and idempotency. PostgreSQL row locking serializes concurrent analysis and reuses the first committed assessment without a second provider call.
- [x] Run unit, persisted-lifecycle, integrity, retry and PostgreSQL tests. CI run [52126833955](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52126833955): each Windows Python version completed 469 passed / 16 skipped; PostgreSQL integration completed 16 passed; Ruff lint/format, strict mypy and dashboard JavaScript checks passed.

**Verified semantic/persistence evidence — 2026-12-27 (CI run [52128938700](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52128938700), code head `62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3`):**
- Windows Python 3.11, 3.12 and 3.13 each completed **475 passed, 16 skipped**.
- PostgreSQL migrations/integration completed **16 passed**. Alembic upgrade succeeded on the single 0008 → 0009_audit_append_only → 0010_news_assessment_immutable chain; the append-only trigger rejected UPDATE and DELETE.
- Ruff lint/format passed; strict mypy reported no issues in 65 source files; dashboard JavaScript validation passed.
- Schema v1.1 requires relevance/materiality, derives confidence from uncertainty, controls event taxonomy/horizon and separates provider semantic output from application-owned provenance. Regression tests cover alias normalization, unknown-category/horizon abstention, missing scores, calibration-claim override, legacy cache invalidation and schema separation.

**Verified code-level evidence — 2026-12-27 (CI run [52126833955](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52126833955), code head `01bb043491b1bf667c3fc3eaf094ccc66a3ef2ed`):**
- Windows Python 3.11, 3.12 and 3.13 each completed **469 passed, 16 skipped**.
- PostgreSQL migration/integration completed **16 passed**. Alembic upgrade succeeded with the linear 0008 → 0009_audit_append_only → 0010_news_assessment_immutable chain; the assessment trigger rejected both UPDATE and DELETE.
- Ruff lint and format passed; strict mypy reported no issues in 65 source files; dashboard JavaScript validation passed.
- Added regression coverage for mandatory non-empty evidence spans and for rejecting cached analyzed assessments whose evidence spans are missing or not present in the exact stored article summary.

**Verified/partial evidence — 2026-12-27 (commit `50633c3186a54eae339217656d892784a553cdfa`, CI run [52109799008](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52109799008)):**
- Agent 4's OpenAI-compatible provider now reads no more than `LOCAL_LLM_MAX_RESPONSE_BYTES + 1` bytes before parsing. The default cap is 2,000,000 bytes; configuration accepts only integer values from 1 through 10,000,000.
- Oversized responses fail with `LocalModelError`; no cloud fallback is introduced. Agent 4 retains its explicit abstention path for unavailable or invalid model output.
- Added provider tests for bounded reads, oversized responses and invalid limits; added settings tests for default, configured and invalid values; added a factory test proving the configured limit reaches the HTTP adapter.
- CI run [52109799008](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52109799008): Windows Python 3.11, 3.12 and 3.13 each completed **462 passed, 15 skipped**; Ruff lint/format, strict mypy and dashboard JavaScript checks passed. PostgreSQL migration/integration completed **15 passed**.

**Still open in 1.4:** target-Windows local model runtime/health validation and model quality/latency benchmarking; canonical instrument-universe resolution; and calibration/acceptance thresholds for relevance, materiality, uncertainty and derived confidence. The semantic scores are currently explicitly uncalibrated. The transport cap and CI tests do not certify the selected model's analytical quality.

### 1.5 Cross-agent M4 acceptance
- [x] Verify Agent 01 → Agent 02 end-to-end flow using persisted market data.
- [x] Verify Agent 03 → Agent 04 end-to-end flow using persisted article revisions.
- [x] Verify normal provider output and no-model/abstention modes at the adapter/contract level.
- [x] Verify persisted cross-agent schema compatibility and version handling, including legacy v1 payloads and rejection of unsupported versions.
- [x] Verify failure propagation, restart recovery and idempotency.
- [ ] Reconcile the complete M4 specification/acceptance matrix.
- [ ] Complete target-Windows MT5 read-only commissioning.
- [ ] Complete target-Windows local-model runtime, quality and latency validation.
- [ ] Obtain operator approval for production news-source allowlist and provider terms.

**Verified evidence — 2026-12-27 (commit `9ac1373`, CI run [52074157753](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52074157753)):**
- Agent 01 → 02 persisted market-data/point-in-time feature flow is covered by the existing M4 integration test in `tests/test_agents_m4.py`.
- Agent 03 → 04 persisted article lifecycle is covered for successful analysis/cache reuse, transient model outage/restart recovery, and point-in-time article corrections.
- `NewsArticleContent` is now a strict, versioned v1 contract. Agent 04 validates schema version and revision identity before content-hash verification and before any assessment-cache reuse. Legacy payloads without explicit version/identity fields remain readable as v1; unsupported versions and mismatched identities fail closed.
- `NewsIntelligence` outputs carry schema version v1. Automated coverage includes provider success, `llm_disabled` abstention, transient outage retry, schema mismatch and legacy compatibility.
- CI result: each Windows Python version (3.11/3.12/3.13) completed **402 passed, 9 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. The dedicated PostgreSQL migrations/integration job passed.

**Still open:** full M4 acceptance-matrix reconciliation; actual target-Windows MT5 commissioning; real local-model quality/latency validation on target hardware; and operator approval of the source allowlist/terms. These are not proven by mocked provider tests or CI.

## 2. MT5 connection and target-environment commissioning
- [ ] Detect and validate the installed MT5 terminal path.
- [ ] Verify terminal startup, login state and connection health.
- [ ] Verify demo account identity and reject unknown/live account modes.
- [ ] Read account metadata, balance, equity, free margin and currency.
- [ ] Discover actual broker symbols; never assume broker suffixes.
- [ ] Discover contract size, digits, point, tick size/value, volume limits and trading sessions.
- [ ] Read Bid/Ask, spread and quote timestamps.
- [ ] Retrieve bars and available history for approved symbols/timeframes.
- [ ] Verify broker-server time semantics and UTC conversion against real terminal data.
- [ ] Verify reconnect behavior, terminal restart and stale-quote handling.
- [ ] Verify MT5 read-only mode cannot submit or modify orders.
- [ ] Run the documented operator commissioning procedure on the target Windows machine.
- [ ] Store sanitized commissioning evidence and record any broker-specific limitations.

## 3. Local AI runtime and model selection
- [ ] Inventory CPU, RAM, GPU, VRAM, storage and Windows environment on development PC.
- [ ] Inventory the actual deployment laptop hardware and available storage.
- [ ] Define CPU-first resource and latency budgets.
- [ ] Compare candidate open-weight language models and applicable licenses.
- [ ] Compare quantized model sizes, context windows and inference runtimes.
- [ ] Benchmark analytical quality on a fixed, versioned financial evaluation set.
- [ ] Benchmark latency, throughput, memory use and stability on target hardware.
- [ ] Evaluate Persian/English news handling if required by selected sources.
- [ ] Select a model only after measured quality/resource comparison.
- [ ] Implement a provider-neutral local inference adapter.
- [ ] Implement model discovery, configuration and runtime health checks.
- [ ] Implement request timeout, cancellation, retry and unavailable-model handling.
- [ ] Validate structured output and reject malformed or unsupported claims.
- [ ] Record model name, quantization, runtime, prompt/template and version per inference.
- [ ] Verify model replacement does not require architectural changes.
- [ ] Complete target-Windows installation and repeatable benchmark evidence.

## 4. News and economic-information sources
- [ ] Inventory official central-bank and government/statistical sources.
- [ ] Inventory permitted market-news and RSS/Atom sources.
- [ ] Review source licenses, terms, rate limits and attribution requirements.
- [ ] Evaluate Forex Factory as a candidate; automate collection only if its terms permit it.
- [ ] Define provider allowlist and source-priority/credibility metadata.
- [ ] Implement economic-calendar ingestion where an approved source exists.
- [ ] Normalize event names, currencies, affected instruments and timestamps.
- [ ] Store publication time separately from collection time.
- [ ] Detect duplicate, revised and withdrawn news/events.
- [ ] Map news and economic events to supported instruments.
- [ ] Implement source health checks, rate limits and provider-specific error handling.
- [ ] Obtain explicit operator approval before enabling real source collection.

## 5. Agent 05 — Price Forecasting
- [ ] Define forecast contract, input schema and output schema.
- [ ] Define supported instruments and forecast horizons.
- [ ] Define point-in-time training/inference data boundaries.
- [ ] Establish simple baseline forecasts for comparison.
- [ ] Evaluate candidate statistical and machine-learning models.
- [ ] Evaluate deep-learning/LLM-assisted methods only where measurable benefit exists.
- [ ] Implement Ichimoku calculations with documented parameters and warm-up rules.
- [ ] Implement candlestick and market-structure features.
- [ ] Incorporate Agent 02 quantitative features.
- [ ] Incorporate Agent 04 news assessments without future leakage.
- [ ] Produce directional scenarios and forecast price ranges.
- [ ] Produce expected High/Low or target zones for each horizon where justified.
- [ ] Represent uncertainty, confidence and invalidation conditions.
- [ ] Store immutable forecast records with model/data/prompt versions.
- [ ] Freeze predictions before outcomes are revealed in backtests.
- [ ] Evaluate MAE/RMSE and suitable directional/probabilistic metrics.
- [ ] Calibrate forecast confidence and monitor drift.
- [ ] Generate an auditable forecast report.

## 6. Agent 06 — Trading Decision
- [ ] Define decision input/output contract and versioning.
- [ ] Combine Agent 02, Agent 04 and Agent 05 outputs with freshness checks.
- [ ] Define BUY, SELL and NO_TRADE states.
- [ ] Define conflict resolution and mandatory abstention rules.
- [ ] Calculate signal strength and calibrated confidence.
- [ ] Define entry, stop-loss and take-profit proposal rules.
- [ ] Calculate risk/reward and reject invalid proposals.
- [ ] Include spread, volatility, session and liquidity constraints.
- [ ] Prevent contradictory or duplicate decisions.
- [ ] Record machine-readable reasons and evidence references.
- [ ] Record model, strategy and configuration versions.
- [ ] Evaluate decisions against later outcomes without changing frozen decisions.
- [ ] Test stale inputs, missing agents, disagreement and NO_TRADE behavior.

## 7. Agent 09 — Researcher and Teacher
- [ ] Define research/evaluation input and output contracts.
- [ ] Ingest closed-trade and backtest outcomes with provenance.
- [ ] Analyze profitable and losing trades separately.
- [ ] Attribute errors to forecast, decision, execution, risk or data quality.
- [ ] Compare frozen forecasts/decisions with realized outcomes.
- [ ] Identify recurring market and strategy patterns.
- [ ] Build a versioned knowledge base with source references.
- [ ] Separate observed facts, hypotheses and recommendations.
- [ ] Generate reproducible improvement briefs.
- [ ] Propose candidate changes without directly activating them.
- [ ] Route candidates to Agent 10 for leakage-free evaluation.
- [ ] Preserve prior knowledge versions and audit changes.
- [ ] Prevent post-outcome information from leaking into historical decisions.
- [ ] Report per-agent and system-level performance.

## 8. Agent 10 — Walk-Forward Backtesting
- [ ] Define the event-time simulation contract and deterministic replay.
- [ ] Define data coverage and minimum history acceptance criteria.
- [ ] Implement chronological train/validation/test folds.
- [ ] Implement sequential reveal at historical decision checkpoints.
- [ ] Freeze predictions and decisions before revealing subsequent bars/events.
- [ ] Hash frozen outputs and maintain an immutable evaluation trail.
- [ ] Seal holdout data and prevent strategy/model tuning against it.
- [ ] Simulate order lifecycle and realistic broker constraints.
- [ ] Model spread, commission, slippage, swap and applicable fees.
- [ ] Model rejected orders, partial fills and execution delays where supported.
- [ ] Start the agreed reference scenario with $100 initial capital.
- [ ] Calculate balance, equity, net return and exposure.
- [ ] Calculate drawdown, win rate, expectancy and profit factor.
- [ ] Calculate risk-adjusted metrics with documented assumptions.
- [ ] Report trade count, holding time and per-instrument results.
- [ ] Compare strategy/model/agent versions on identical folds.
- [ ] Run leakage tests for features, labels, normalization and news timestamps.
- [ ] Generate reproducible fold-level and aggregate reports.
- [ ] Benchmark runtime and memory against an explicitly approved target.

## 9. Agent 08 — Portfolio and Risk Management
- [ ] Define portfolio state and risk-decision contracts.
- [ ] Implement Decimal-based position sizing.
- [ ] Calculate risk per trade from approved stop distance and instrument metadata.
- [ ] Define and enforce per-trade risk limits.
- [ ] Define daily loss, total drawdown and exposure limits.
- [ ] Define maximum concurrent positions and order counts.
- [ ] Evaluate cross-symbol correlation and concentration.
- [ ] Calculate margin requirements and free-margin constraints.
- [ ] Account for open positions and pending orders.
- [ ] Reject invalid, stale or incomplete risk inputs.
- [ ] Enforce limits atomically under concurrent requests.
- [ ] Implement single-use, payload-bound approval tokens.
- [ ] Bind approval to account, symbol, side, volume, SL/TP and decision identity.
- [ ] Audit every approval, rejection and limit change.
- [ ] Test boundary values, concurrency, replay and token misuse.

## 10. Agent 07 — Demo Order Execution
- [ ] Keep execution disabled until the explicit M8/operator approval gate is satisfied.
- [ ] Define order request, response and lifecycle contracts.
- [ ] Require valid Agent 06 decision and Agent 08 risk approval.
- [ ] Implement all documented pre-order safety gates (12-point gate).
- [ ] Revalidate account mode, terminal state and symbol metadata immediately before submission.
- [ ] Validate volume, price, stop distance, SL and TP against broker rules.
- [ ] Check spread, quote freshness, margin and market/session state.
- [ ] Run broker OrderCheck before submission.
- [ ] Implement idempotency keys and duplicate-order prevention.
- [ ] Submit demo orders only.
- [ ] Handle broker retcodes, timeouts and uncertain submission outcomes safely.
- [ ] Track order, deal and position identifiers.
- [ ] Reconcile local state with actual MT5 state.
- [ ] Manage allowed SL/TP modifications with fresh risk validation.
- [ ] Verify protective SL placement and detect missing protection.
- [ ] Implement emergency stop and safe shutdown behavior.
- [ ] Audit the complete order lifecycle.
- [ ] Test rejection, partial fill, timeout, duplicate, disconnect and reconciliation paths.
- [ ] Obtain operator acceptance on the target demo account.

## 11. Master Supervisor and inter-agent orchestration
- [ ] Define Supervisor role as supervisory service, not an eleventh trading agent.
- [ ] Define lifecycle, checkpoints and permitted transitions.
- [ ] Define dependency graph and execution order for all ten agents.
- [ ] Define typed handoff contracts and schema compatibility rules.
- [ ] Implement scheduling, job state and durable checkpoints.
- [ ] Implement bounded concurrency and resource limits.
- [ ] Implement timeout, cancellation, retry and dead-letter/error handling.
- [ ] Validate agent output freshness, provenance and integrity.
- [ ] Detect conflicting or incomplete agent outputs.
- [ ] Enforce fail-closed behavior when required agents are unavailable.
- [ ] Keep Supervisor outside the order-execution critical path.
- [ ] Prevent Supervisor/Teacher from changing active strategies, risk limits, model aliases or orders without explicit approval.
- [ ] Route improvement briefs to Agent 09 and require Agent 10 evaluation.
- [ ] Implement operator-assisted interim workflow and audit trail.
- [ ] Add health/status visibility for each agent and orchestration cycle.
- [ ] Test restart, duplicate jobs, partial failure and full-cycle recovery.

## 12. API and Web Dashboard
- [ ] Finalize backend/API architecture and typed request/response schemas.
- [ ] Implement local authentication and secure session handling.
- [ ] Implement CSRF protection and secure password/token storage.
- [ ] Bind to loopback by default; do not expose publicly in v1.
- [ ] Implement dashboard overview and system health.
- [ ] Implement account and market-data views.
- [ ] Implement price charts and technical-analysis views.
- [ ] Implement forecasts and scenario views.
- [ ] Implement decisions and signal explanations.
- [ ] Implement news and economic-event views.
- [ ] Implement open positions, orders and trade history views.
- [ ] Implement portfolio/risk views.
- [ ] Implement agent status and orchestration views.
- [ ] Implement backtest and performance reports.
- [ ] Implement settings and operator controls with authorization checks.
- [ ] Implement logs, alerts and audit-history views.
- [ ] Implement WebSocket/SSE updates with reconnect and stale-state handling.
- [ ] Validate API authorization, input validation and error responses.
- [ ] Test dashboard JavaScript and end-to-end operator workflows.

## 13. Logging, monitoring and reporting
- [ ] Define structured log schema and correlation IDs.
- [ ] Log agent starts, completions, failures and retries.
- [ ] Log model requests, versions, latency and validation outcomes without leaking secrets.
- [ ] Log data ingestion and data-quality events.
- [ ] Log decisions, risk approvals/rejections and order lifecycle events.
- [ ] Log operator actions and configuration changes.
- [ ] Monitor MT5, database, model runtime and API health.
- [ ] Monitor CPU, RAM, GPU/VRAM, disk and process health.
- [ ] Define alert severity and actionable alert messages.
- [ ] Implement daily, weekly and monthly reports.
- [ ] Implement forecast, decision, strategy and per-agent performance reports.
- [ ] Define log retention, rotation and privacy rules.
- [ ] Test monitoring behavior during service/network failures.

## 14. Windows installation, updates and service management
- [ ] Define supported Windows editions and hardware profile.
- [ ] Implement prerequisite and disk-space checks.
- [ ] Implement Python/runtime and virtual-environment setup.
- [ ] Install and configure pinned application dependencies.
- [ ] Install/configure PostgreSQL and create application database.
- [ ] Apply migrations safely after verified backup.
- [ ] Configure MT5 path and read-only/demo account checks.
- [ ] Configure local model runtime and model files.
- [ ] Generate and protect application secrets/configuration.
- [ ] Implement start, stop, restart and health-check scripts.
- [ ] Configure controlled startup on Windows login/boot as approved.
- [ ] Implement installer and upgrade scripts.
- [ ] Verify package integrity before updates.
- [ ] Keep user data separate from application binaries.
- [ ] Implement pre-migration backup and migration tracking.
- [ ] Implement failure-safe update/rollback and maintenance mode.
- [ ] Implement diagnostics and uninstall procedures.
- [ ] Test installation and upgrade on the actual target laptop.

## 15. Backup and recovery
- [ ] Define backup scope, frequency, retention and storage destination.
- [ ] Back up PostgreSQL consistently using native tools.
- [ ] Back up configuration and required secrets securely.
- [ ] Back up market/news history and immutable analytical records as required.
- [ ] Back up forecasts, decisions, trades, audit logs and knowledge base.
- [ ] Back up reports and operator-managed artifacts.
- [ ] Automate scheduled backups and report success/failure.
- [ ] Verify backup integrity and detect incomplete archives.
- [ ] Maintain versioned backups and protect against accidental deletion.
- [ ] Document full and selective restore procedures.
- [ ] Test restore into an isolated environment.
- [ ] Test recovery after interrupted update/migration.
- [ ] Define and verify recovery-point and recovery-time objectives.
- [ ] Document emergency recovery steps.

## 16. Security, quality, performance and acceptance testing
- [ ] Maintain unit-test coverage for critical logic and safety gates.
- [ ] Maintain integration tests for database, agents and adapters.
- [ ] Maintain PostgreSQL-specific migration, concurrency and append-only tests.
- [ ] Maintain Windows Python-version CI matrix.
- [ ] Run Ruff lint and formatting checks.
- [ ] Run strict mypy on configured application scopes.
- [ ] Validate dashboard JavaScript and API contracts.
- [ ] Test no-lookahead/leakage controls across the full backtest pipeline.
- [ ] Test demo-only and fail-closed account safeguards.
- [ ] Test authentication, authorization, CSRF and secret handling.
- [ ] Test dependency/security vulnerabilities and update policy.
- [ ] Test malformed inputs, network failures, timeouts and resource exhaustion.
- [ ] Test long-running stability and controlled shutdown.
- [ ] Benchmark API, model inference, ingestion and backtest performance.
- [ ] Validate resource use on target hardware.
- [ ] Execute end-to-end acceptance from data ingestion through reports.
- [ ] Execute demo execution acceptance only after its explicit approval gate.
- [ ] Record all known limitations and unresolved risks before release.

## 17. Documentation and release
- [ ] Keep architecture and component diagrams aligned with implementation.
- [ ] Document each agent's responsibilities, contracts, configuration and failure modes.
- [ ] Document database schema, migrations and retention.
- [ ] Document MT5 setup, broker-time policy and read-only commissioning.
- [ ] Document local AI installation, model selection and benchmark results.
- [ ] Document news providers, permissions and source limitations.
- [ ] Document forecast methodology and evaluation metrics.
- [ ] Document trading decisions and risk controls.
- [ ] Document walk-forward methodology and leakage safeguards.
- [ ] Document demo order lifecycle and emergency stop.
- [ ] Document Supervisor operation and operator-assisted workflow.
- [ ] Document API and dashboard operation.
- [ ] Document Windows installation, updates and troubleshooting.
- [ ] Document backup and recovery.
- [ ] Maintain operator runbooks and acceptance checklists.
- [ ] Prepare release notes, versioning and known-issues list.
- [ ] Build and verify release package.
- [ ] Complete final release acceptance and sign-off.

## Initial repository reconciliation (2026-12-27)

This is the initial evidence snapshot, not a declaration that all tasks in a section are complete.

### Verified repository/CI facts
- The active branch at reconciliation was `main`, commit `a6beafe11f3bd40bb2e132d348857af7a62e87df`.
- GitHub Actions run [52067028598](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52067028598) completed successfully on that commit.
- The run's PostgreSQL migrations/integration job and Windows Python 3.11, 3.12 and 3.13 quality jobs all concluded successfully.
- The Windows jobs include unit tests, dashboard JavaScript syntax, Ruff lint, Ruff format and strict mypy.
- The repository already contains detailed specifications for agents, forecasting/decision pipeline, backtesting, local AI, Supervisor, risk, dashboard, MT5 and Windows deployment.

### Known open M4 acceptance gates
- Target-Windows MT5 read-only commissioning remains operator-run and is not proven by CI.
- Local-model analytical quality, latency, context limits and target-Windows runtime require real target-environment validation.
- The RSS/news-source allowlist and applicable provider terms/rate limits require operator approval.
- The complete Agent 01–04 acceptance matrix still requires reconciliation against the full specification.
- A green CI run does not close these operator/environment gates.

### Status discipline for later milestones
- Agents 05–06, Agents 09–10, Agent 08, Agent 07, Supervisor, API/dashboard and Windows release tasks must be audited individually against current code and tests before their checkboxes are changed.
- Recommendations or provisional performance targets in planning documents are not approved requirements unless an operator decision explicitly approves them.
- Demo-only restriction remains in force. No live trading is authorized.

## Change log
- 2026-12-27: Created the detailed 17-section project completion checklist and initial repository/CI evidence snapshot. All individual task checkboxes remain NOT AUDITED until reconciled with implementation evidence.


## Developer handoff documentation — 2026-12-27

- [x] Add source-reconciled developer entry manual at `docs/DEVELOPER_BUILD_MANUAL.md` (commit `d02254586d74c25b88fd346a40f5e5d2e5a8016e`). It covers onboarding, actual repository paths, agent implementation map, safety boundaries, database/migration rules, development commands, change workflow, definition of done and known handoff blockers.
- [x] Link the developer manual from `README.md`.
- [x] Align the Windows deployment guide's local-model references with the approved Unsloth Desktop/Studio runtime.
- [ ] Complete source-to-requirement reconciliation for all checklist items. The new manual does not close this work.
- [ ] Produce the exact API/event, database schema, agent implementation and operations references listed in the developer manual.

**Checklist count snapshot at this documentation pass:** 52 verified complete, 7 in progress, 1 blocked and 264 not yet audited. These are checkbox counts only; they are not a project completion percentage. Existing Agent 05–10 and Supervisor source/tests require individual evidence review before any status change.

**Repository baseline:** manual initially inspected commit `dd2f529af24c9a85f2f012bf21c759b9cfdce190`; CI run `52129209438` succeeded across Windows Python 3.11/3.12/3.13 quality jobs and PostgreSQL migration/integration. Subsequent documentation commits must have their own CI result checked before handoff sign-off.


## Additional source-derived handoff references — 2026-12-27

- [x] Add `docs/AGENT_IMPLEMENTATION_REFERENCE.md` with inspected public agent service entry points and linked tests (commit to be recorded in repository history).
- [x] Add `docs/API_AND_EVENT_CONTRACTS.md` with actual authenticated dashboard, Supervisor and AG-UI route inventory.
- [x] Add `docs/DATABASE_SCHEMA_REFERENCE.md` with ORM table inventory, persistence invariants and migration workflow.
- [ ] Verify every public signature and API response schema against source during implementation changes; these references are baseline snapshots, not generated contracts.
- [ ] Complete the full test-to-requirement traceability matrix and target-machine acceptance evidence.


## Developer handoff package — refreshed 2026-12-27

The following documentation artifacts are present on `main` and linked from `README.md`:

- [x] `docs/DEVELOPER_HANDOFF.md` — first-day start page and mandatory reading order.
- [x] `docs/DEVELOPER_BUILD_MANUAL.md` — product scope, source map, safety rules, workflow and definition of done.
- [x] `docs/AGENT_IMPLEMENTATION_REFERENCE.md` — inspected public agent entry points and test map.
- [x] `docs/API_AND_EVENT_CONTRACTS.md` — current dashboard, Supervisor and AG-UI route inventory.
- [x] `docs/DATABASE_SCHEMA_REFERENCE.md` — ORM table inventory, persistence invariants and migration workflow.
- [x] `docs/OPERATIONS_RUNBOOK.md` — commands verified against current script source; absent installer/updater functionality explicitly identified.
- [x] `docs/TEST_AND_ACCEPTANCE_MATRIX.md` — major requirement-to-source/test/CI/target evidence traceability.
- [x] `docs/KNOWN_ISSUES_AND_DECISIONS.md` — binding decisions and unresolved blockers.
- [x] README.md links the handoff package and distinguishes current implementation from product completion.

**Important status boundary:** these checkboxes mean the documentation files were created and linked. They do not mean the underlying product requirements are complete or target-machine accepted. The main completion checklist above remains the authoritative product-status ledger; its older item-by-item evidence still requires reconciliation.

**Latest documentation baseline before this checklist update:** source tree inspected at `03d2a91d820ea564d2007c60d8bc42ab6168e0de`. The current CI run must be checked against the final commit after all documentation writes. The prior run [52139175204](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52139175204) passed all four configured jobs at its commit.
