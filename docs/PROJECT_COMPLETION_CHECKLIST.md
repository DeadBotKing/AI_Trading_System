# Project Completion Checklist — AI Trading System

**File:** `docs/PROJECT_COMPLETION_CHECKLIST.md`  
**Purpose:** Detailed, persistent execution checklist for the complete product.  
**Tracking branch:** `main` only. Do not create a development branch for checklist maintenance or implementation.  
**Last documentation update:** 2026-12-30 — operator-run local Qwen target tests and Chronos-3 Small download status recorded. This does not constitute a full source reconciliation.  
**Historical baseline commit:** a6beafe11f3bd40bb2e132d348857af7a62e87df (retained for audit history).  
**Overall completion:** Not recalculated in this document. The previously quoted ~40% is an older engineering estimate, not a verified measurement.

> [!IMPORTANT]
> An unchecked item means **not yet reconciled with implementation evidence**. It does not automatically mean that no code exists. Mark an item complete only after checking the relevant implementation, tests, documentation and (where applicable) target-machine acceptance evidence. CI success alone does not prove real MT5 commissioning, local-model quality, or end-to-end product readiness.

## Status and evidence rules

Use one status per task:
- `[ ] NOT AUDITED` — implementation status has not yet been checked against evidence.
- `[~] IN PROGRESS` — implementation or validation is underway.
- `[x] VERIFIED COMPLETE` — code/configuration exists and the required tests or operator acceptance evidence pass.
- `[!] BLOCKED` — blocked by a documented dependency, decision, external permission or environment.
- `[n] NOT IMPLEMENTED` — inspected and confirmed absent from the current source tree; remains planned unless explicitly excluded.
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
- [x] Reconcile each checklist item against code, tests and acceptance documents.
- [x] Keep this checklist updated in the same commit as material scope/status changes.
- [x] Record all approved changes to scope, assumptions and acceptance thresholds; do not silently convert recommendations into requirements.

## 1. Agents 01–04 — completion and acceptance

### 1.1 Agent 01 — Market Data Collector
- [x] Audit MT5 connection lifecycle, explicit/automatic terminal initialization and terminal diagnostics; actual target path/build confirmation remains external.
- [x] Audit account-mode and demo-identity verification.
- [x] Audit broker symbol discovery and contract metadata.
- [x] Audit Bid/Ask, ticks, OHLC bars, spread and available volume fields.
- [x] Audit supported timeframe mapping, unsupported-timeframe failure and broker availability handling; actual broker availability remains target evidence.
- [x] Audit bounded maximum available history, MT5 closed-bar index, terminal/request limits and coverage reporting; actual target history depth remains external.
- [x] Audit source time, receive time, broker time and UTC provenance.
- [x] Audit duplicate, gap, stale, malformed and out-of-order data handling.
- [x] Audit append-only bar revisions and correction handling.
- [x] Audit fetch-all-before-persist behavior and no-partial-persistence guarantees.
- [x] Audit transaction boundaries; broker/network calls must not run inside caller-owned DB transactions.
- [x] Audit reconnect, timeout, retry and terminal-shutdown behavior.
- [x] Audit metrics, structured logs and durable collection-run audit records.
- [x] Run mocked lifecycle/failure, ingestion, API and PostgreSQL acceptance tests; actual terminal restart/network recovery remains external.


**Verified/partial evidence — 2026-12-27 (commit `a648cb0`, CI run [52075033569](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52075033569)):**
- Verified demo identity/account-mode checks, read-only quote/OHLC contracts, tick-volume/spread fields, UTC epoch normalization, broker-local winter/summer display conversion and DST-safe UTC instant handling.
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

**Still open in 1.1:** target-terminal path/build/login verification and actual broker reconnect/restart commissioning; full broker/timeframe availability and actual Alpari history-depth coverage; broker session-window calendar (not exposed by a documented stable Python API); and real-terminal failure/restart acceptance. The audit ledger and caller outcome lifecycle are implemented and CI-verified, but CI uses mocked MT5 and does not commission the user's real terminal. The new `instrument_contract_revisions` table is the authoritative append-only observation history; `Instrument.contract_spec` remains a mutable current snapshot for compatibility. Legacy instruments are backfilled at migration time only (not retroactively at their original `effective_from_utc`), and their pre-migration contract-change history cannot be reconstructed.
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
- [~] Resolve extracted symbols against the canonical instrument universe and broker-symbol aliases.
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

**Target-machine evidence added — 2026-12-30:** see [Local Model Evaluation Record](LOCAL_MODEL_EVALUATION_2026-12-30.md).
- Qwen2.5-Coder-14B Q4_K_M was served locally through the OpenAI-compatible API on the Windows 11 desktop. Health/model discovery, strict JSON/schema, controlled macroeconomic consistency, abstention and one paired Persian/English consistency test passed.
- The controlled tests are preliminary prompt-level evidence only. They do not establish broad financial-news reasoning quality, evidence fidelity on real Agent 03 articles, calibrated confidence, instrument alias coverage or profitable signals.
- One short CPU-only request measured 2.69 output tokens/s, 22.66 seconds for 61 output tokens, 8.20 GB peak private memory and 4.81 GB system-available RAM after the request. This is too slow for frequent/latency-sensitive news analysis and leaves limited RAM headroom.
- **Disposition:** local serving and limited controlled behavior are demonstrated; target-model quality/runtime acceptance remains open. Do not mark Agent 04 or Phase 03 complete.

### 1.5 Cross-agent M4 acceptance
- [x] Verify Agent 01 → Agent 02 end-to-end flow using persisted market data.
- [x] Verify Agent 03 → Agent 04 end-to-end flow using persisted article revisions.
- [x] Verify normal provider output and no-model/abstention modes at the adapter/contract level.
- [x] Verify persisted cross-agent schema compatibility and version handling, including legacy v1 payloads and rejection of unsupported versions.
- [x] Verify failure propagation, restart recovery and idempotency.
- [~] Reconcile the complete M4 specification/acceptance matrix.
- [!] Complete target-Windows MT5 read-only commissioning.
- [!] Complete target-Windows local-model runtime, quality and latency validation.
- [!] Obtain operator approval for production news-source allowlist and provider terms.

**Verified evidence — 2026-12-27 (commit `9ac1373`, CI run [52074157753](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52074157753)):**
- Agent 01 → 02 persisted market-data/point-in-time feature flow is covered by the existing M4 integration test in `tests/test_agents_m4.py`.
- Agent 03 → 04 persisted article lifecycle is covered for successful analysis/cache reuse, transient model outage/restart recovery, and point-in-time article corrections.
- `NewsArticleContent` is now a strict, versioned v1 contract. Agent 04 validates schema version and revision identity before content-hash verification and before any assessment-cache reuse. Legacy payloads without explicit version/identity fields remain readable as v1; unsupported versions and mismatched identities fail closed.
- `NewsIntelligence` outputs carry schema version v1. Automated coverage includes provider success, `llm_disabled` abstention, transient outage retry, schema mismatch and legacy compatibility.
- CI result: each Windows Python version (3.11/3.12/3.13) completed **402 passed, 9 skipped**; Ruff, strict mypy and dashboard JavaScript checks passed. The dedicated PostgreSQL migrations/integration job passed.

**Still open:** full M4 acceptance-matrix reconciliation; actual target-Windows MT5 commissioning; real local-model quality/latency validation on target hardware; and operator approval of the source allowlist/terms. These are not proven by mocked provider tests or CI.

## 2. MT5 connection and target-environment commissioning
- [x] Implement explicit/automatic terminal initialization and capture the actual terminal executable/data paths; target-path confirmation remains [!].
- [x] Verify mocked terminal initialization, connection state and account identity lifecycle; target startup/login evidence remains [!].
- [x] Verify exact demo identity and fail-closed rejection of unknown, contest, real and mismatched accounts.
- [x] Read account identity plus balance, equity, margin, free margin, currency, leverage and floating P/L through read-only contracts.
- [x] Enumerate actual broker symbols and use exact broker names; target symbol aliases/suffixes remain [!].
- [~] Read contract size, digits, point, tick size/value, volume limits and stop/freeze levels. Weekday trading-session windows are not exposed by a documented stable Python binding and remain unresolved; do not infer them.
- [x] Read validated positive Bid/Ask, derived spread and UTC tick event timestamp with separate receive/availability time.
- [x] Retrieve bounded closed bars and report available history/terminal limits; actual target symbols, timeframes and depth remain [!].
- [!] Compare the official UTC epoch contract and broker-local display against real terminal data. Code now treats MT5 epochs as UTC and never applies a second broker offset.
- [x] Verify explicit reconnect/lifecycle and stale/future quote behavior with mocks; actual terminal restart and broker/network outage tests remain [!].
- [x] Verify MT5 read-only mode cannot submit or modify orders.
- [!] Run the documented operator commissioning procedure on the target Windows machine.
- [!] Store sanitized commissioning evidence and record any broker-specific limitations.

## 3. Local AI runtime and model selection
- [~] Inventory CPU, RAM, GPU, VRAM, storage and Windows environment on development PC.
- [!] Inventory the actual deployment laptop hardware and available storage.
- [~] Define CPU-first resource and latency budgets.
- [n] Compare candidate open-weight language models and applicable licenses.
- [n] Compare quantized model sizes, context windows and inference runtimes.
- [!] Benchmark analytical quality on a fixed, versioned financial evaluation set.
- [!] Benchmark latency, throughput, memory use and stability on target hardware.
- [!] Evaluate Persian/English news handling if required by selected sources.
- [~] Select a model only after measured quality/resource comparison.
- [x] Implement a provider-neutral local inference adapter.
- [~] Implement model discovery, configuration and runtime health checks.
- [~] Implement request timeout, cancellation, retry and unavailable-model handling.
- [x] Validate structured output and reject malformed or unsupported claims.
- [~] Record model name, quantization, runtime, prompt/template and version per inference.
- [~] Verify model replacement does not require architectural changes.
- [!] Complete target-Windows installation and repeatable benchmark evidence.

## 4. News and economic-information sources
- [~] Inventory official central-bank and government/statistical sources.
- [~] Inventory permitted market-news and RSS/Atom sources.
- [!] Review source licenses, terms, rate limits and attribution requirements.
- [x] Evaluate Forex Factory as a candidate; automate collection only if its terms permit it.
- [~] Define provider allowlist and source-priority/credibility metadata.
- [n] Implement economic-calendar ingestion where an approved source exists.
- [n] Normalize event names, currencies, affected instruments and timestamps.
- [x] Store publication time separately from collection time.
- [x] Detect duplicate, revised and withdrawn news/events.
- [~] Map news and economic events to supported instruments.
- [x] Implement source health checks, rate limits and provider-specific error handling.
- [!] Obtain explicit operator approval before enabling real source collection.

## 5. Agent 05 — Price Forecasting
- [x] Define forecast contract, input schema and output schema.
- [~] Define supported instruments and forecast horizons.
- [x] Define point-in-time training/inference data boundaries.
- [x] Establish simple baseline forecasts for comparison.
- [~] Evaluate candidate statistical and machine-learning models.
- [~] Chronos-3 Small candidate downloaded by operator on 2026-12-30. **Download reported; local path, artifact integrity, license, runtime compatibility, model loading, latency/resource use and forecast quality are not yet verified.** Evaluate against naive/statistical baselines using the Phase 05 chronological walk-forward and sealed-holdout protocol; do not treat download/load success as forecasting acceptance.
- [n] Evaluate deep-learning/LLM-assisted methods only where measurable benefit exists.
- [x] Implement Ichimoku calculations with documented parameters and warm-up rules.
- [~] Implement candlestick and market-structure features.
- [x] Incorporate Agent 02 quantitative features.
- [n] Incorporate Agent 04 news assessments without future leakage.
- [x] Produce directional scenarios and forecast price ranges.
- [~] Produce expected High/Low or target zones for each horizon where justified.
- [~] Represent uncertainty, confidence and invalidation conditions.
- [x] Store immutable forecast records with model/data/prompt versions.
- [x] Freeze predictions before outcomes are revealed in backtests.
- [~] Evaluate MAE/RMSE and suitable directional/probabilistic metrics.
- [~] Calibrate forecast confidence and monitor drift.
- [~] Generate an auditable forecast report.

## 6. Agent 06 — Trading Decision
- [x] Define decision input/output contract and versioning.
- [~] Combine Agent 02, Agent 04 and Agent 05 outputs with freshness checks.
- [x] Define BUY, SELL and NO_TRADE states.
- [x] Define conflict resolution and mandatory abstention rules.
- [~] Calculate signal strength and calibrated confidence.
- [x] Define entry, stop-loss and take-profit proposal rules.
- [x] Calculate risk/reward and reject invalid proposals.
- [~] Include spread, volatility, session and liquidity constraints.
- [x] Prevent contradictory or duplicate decisions.
- [x] Record machine-readable reasons and evidence references.
- [x] Record model, strategy and configuration versions.
- [x] Evaluate decisions against later outcomes without changing frozen decisions.
- [x] Test stale inputs, missing agents, disagreement and NO_TRADE behavior.

## 7. Agent 09 — Researcher and Teacher
- [x] Define research/evaluation input and output contracts.
- [~] Ingest closed-trade and backtest outcomes with provenance.
- [~] Analyze profitable and losing trades separately.
- [n] Attribute errors to forecast, decision, execution, risk or data quality.
- [n] Compare frozen forecasts/decisions with realized outcomes.
- [n] Identify recurring market and strategy patterns.
- [x] Build a versioned knowledge base with source references.
- [~] Separate observed facts, hypotheses and recommendations.
- [x] Generate reproducible improvement briefs.
- [x] Propose candidate changes without directly activating them.
- [x] Route candidates to Agent 10 for leakage-free evaluation.
- [x] Preserve prior knowledge versions and audit changes.
- [x] Prevent post-outcome information from leaking into historical decisions.
- [n] Report per-agent and system-level performance.

## 8. Agent 10 — Walk-Forward Backtesting
- [x] Define the event-time simulation contract and deterministic replay.
- [~] Define data coverage and minimum history acceptance criteria.
- [x] Implement chronological train/validation/test folds.
- [x] Implement sequential reveal at historical decision checkpoints.
- [x] Freeze predictions and decisions before revealing subsequent bars/events.
- [x] Hash frozen outputs and maintain an immutable evaluation trail.
- [x] Seal holdout data and prevent strategy/model tuning against it.
- [~] Simulate order lifecycle and realistic broker constraints.
- [x] Model spread, commission, slippage, swap and applicable fees.
- [~] Model rejected orders, partial fills and execution delays where supported.
- [n] Start the agreed reference scenario with $100 initial capital.
- [x] Calculate balance, equity, net return and exposure.
- [x] Calculate drawdown, win rate, expectancy and profit factor.
- [~] Calculate risk-adjusted metrics with documented assumptions.
- [~] Report trade count, holding time and per-instrument results.
- [n] Compare strategy/model/agent versions on identical folds.
- [x] Run leakage tests for features, labels, normalization and news timestamps.
- [x] Generate reproducible fold-level and aggregate reports.
- [n] Benchmark runtime and memory against an explicitly approved target.

## 9. Agent 08 — Portfolio and Risk Management
- [x] Define portfolio state and risk-decision contracts.
- [x] Implement Decimal-based position sizing.
- [x] Calculate risk per trade from approved stop distance and instrument metadata.
- [x] Define and enforce per-trade risk limits.
- [x] Define daily loss, total drawdown and exposure limits.
- [~] Define maximum concurrent positions and order counts.
- [~] Evaluate cross-symbol correlation and concentration.
- [x] Calculate margin requirements and free-margin constraints.
- [x] Account for open positions and pending orders.
- [x] Reject invalid, stale or incomplete risk inputs.
- [~] Enforce limits atomically under concurrent requests.
- [x] Implement single-use, payload-bound approval tokens.
- [x] Bind approval to account, symbol, side, volume, SL/TP and decision identity.
- [~] Audit every approval, rejection and limit change.
- [~] Test boundary values, concurrency, replay and token misuse.

## 10. Agent 07 — Demo Order Execution
- [x] Keep execution disabled until the explicit M8/operator approval gate is satisfied.
- [x] Define order request, response and lifecycle contracts.
- [x] Require valid Agent 06 decision and Agent 08 risk approval.
- [~] Implement all documented pre-order safety gates (12-point gate).
- [x] Revalidate account mode, terminal state and symbol metadata immediately before submission.
- [x] Validate volume, price, stop distance, SL and TP against broker rules.
- [~] Check spread, quote freshness, margin and market/session state.
- [x] Run broker OrderCheck before submission.
- [x] Implement idempotency keys and duplicate-order prevention.
- [x] Submit demo orders only.
- [x] Handle broker retcodes, timeouts and uncertain submission outcomes safely.
- [x] Track order, deal and position identifiers.
- [~] Reconcile local state with actual MT5 state.
- [n] Manage allowed SL/TP modifications with fresh risk validation.
- [x] Verify protective SL placement and detect missing protection.
- [~] Implement emergency stop and safe shutdown behavior.
- [x] Audit the complete order lifecycle.
- [~] Test rejection, partial fill, timeout, duplicate, disconnect and reconciliation paths.
- [!] Obtain operator acceptance on the target demo account.

## 11. Master Supervisor and inter-agent orchestration
- [x] Define Supervisor role as supervisory service, not an eleventh trading agent.
- [~] Define lifecycle, checkpoints and permitted transitions.
- [n] Define dependency graph and execution order for all ten agents.
- [~] Define typed handoff contracts and schema compatibility rules.
- [~] Implement scheduling, job state and durable checkpoints.
- [n] Implement bounded concurrency and resource limits.
- [n] Implement timeout, cancellation, retry and dead-letter/error handling.
- [x] Validate agent output freshness, provenance and integrity.
- [n] Detect conflicting or incomplete agent outputs.
- [~] Enforce fail-closed behavior when required agents are unavailable.
- [x] Keep Supervisor outside the order-execution critical path.
- [x] Prevent Supervisor/Teacher from changing active strategies, risk limits, model aliases or orders without explicit approval.
- [x] Route improvement briefs to Agent 09 and require Agent 10 evaluation.
- [~] Implement operator-assisted interim workflow and audit trail.
- [~] Add health/status visibility for each agent and orchestration cycle.
- [~] Test restart, duplicate jobs, partial failure and full-cycle recovery.

## 12. API and Web Dashboard
- [x] Finalize backend/API architecture and typed request/response schemas.
- [x] Implement local authentication and secure session handling.
- [x] Implement CSRF protection and secure password/token storage.
- [x] Bind to loopback by default; do not expose publicly in v1.
- [x] Implement dashboard overview and system health.
- [~] Implement account and market-data views.
- [n] Implement price charts and technical-analysis views.
- [n] Implement forecasts and scenario views.
- [n] Implement decisions and signal explanations.
- [n] Implement news and economic-event views.
- [n] Implement open positions, orders and trade history views.
- [n] Implement portfolio/risk views.
- [~] Implement agent status and orchestration views.
- [n] Implement backtest and performance reports.
- [n] Implement settings and operator controls with authorization checks.
- [~] Implement logs, alerts and audit-history views.
- [n] Implement WebSocket/SSE updates with reconnect and stale-state handling.
- [x] Validate API authorization, input validation and error responses.
- [~] Test dashboard JavaScript and end-to-end operator workflows.

## 13. Logging, monitoring and reporting
- [~] Define structured log schema and correlation IDs.
- [~] Log agent starts, completions, failures and retries.
- [~] Log model requests, versions, latency and validation outcomes without leaking secrets.
- [~] Log data ingestion and data-quality events.
- [~] Log decisions, risk approvals/rejections and order lifecycle events.
- [n] Log operator actions and configuration changes.
- [~] Monitor MT5, database, model runtime and API health.
- [n] Monitor CPU, RAM, GPU/VRAM, disk and process health.
- [n] Define alert severity and actionable alert messages.
- [n] Implement daily, weekly and monthly reports.
- [n] Implement forecast, decision, strategy and per-agent performance reports.
- [n] Define log retention, rotation and privacy rules.
- [~] Test monitoring behavior during service/network failures.

## 14. Windows installation, updates and service management
- [~] Define supported Windows editions and hardware profile.
- [n] Implement prerequisite and disk-space checks.
- [n] Implement Python/runtime and virtual-environment setup.
- [n] Install and configure pinned application dependencies.
- [n] Install/configure PostgreSQL and create application database.
- [~] Apply migrations safely after verified backup.
- [~] Configure MT5 path and read-only/demo account checks.
- [~] Configure local model runtime and model files.
- [~] Generate and protect application secrets/configuration.
- [n] Implement start, stop, restart and health-check scripts.
- [n] Configure controlled startup on Windows login/boot as approved.
- [n] Implement installer and upgrade scripts.
- [n] Verify package integrity before updates.
- [~] Keep user data separate from application binaries.
- [n] Implement pre-migration backup and migration tracking.
- [n] Implement failure-safe update/rollback and maintenance mode.
- [n] Implement diagnostics and uninstall procedures.
- [!] Test installation and upgrade on the actual target laptop.

## 15. Backup and recovery
- [~] Define backup scope, frequency, retention and storage destination.
- [n] Back up PostgreSQL consistently using native tools.
- [n] Back up configuration and required secrets securely.
- [n] Back up market/news history and immutable analytical records as required.
- [n] Back up forecasts, decisions, trades, audit logs and knowledge base.
- [n] Back up reports and operator-managed artifacts.
- [n] Automate scheduled backups and report success/failure.
- [n] Verify backup integrity and detect incomplete archives.
- [n] Maintain versioned backups and protect against accidental deletion.
- [n] Document full and selective restore procedures.
- [n] Test restore into an isolated environment.
- [n] Test recovery after interrupted update/migration.
- [n] Define and verify recovery-point and recovery-time objectives.
- [n] Document emergency recovery steps.

## 16. Security, quality, performance and acceptance testing
- [x] Maintain unit-test coverage for critical logic and safety gates.
- [x] Maintain integration tests for database, agents and adapters.
- [x] Maintain PostgreSQL-specific migration, concurrency and append-only tests.
- [x] Maintain Windows Python-version CI matrix.
- [x] Run Ruff lint and formatting checks.
- [x] Run strict mypy on configured application scopes.
- [x] Validate dashboard JavaScript and API contracts.
- [x] Test no-lookahead/leakage controls across the full backtest pipeline.
- [x] Test demo-only and fail-closed account safeguards.
- [x] Test authentication, authorization, CSRF and secret handling.
- [n] Test dependency/security vulnerabilities and update policy.
- [~] Test malformed inputs, network failures, timeouts and resource exhaustion.
- [n] Test long-running stability and controlled shutdown.
- [n] Benchmark API, model inference, ingestion and backtest performance.
- [!] Validate resource use on target hardware.
- [!] Execute end-to-end acceptance from data ingestion through reports.
- [!] Execute demo execution acceptance only after its explicit approval gate.
- [x] Record all known limitations and unresolved risks before release.

## 17. Documentation and release
- [~] Keep architecture and component diagrams aligned with implementation.
- [x] Document each agent's responsibilities, contracts, configuration and failure modes.
- [x] Document database schema, migrations and retention.
- [x] Document MT5 setup, broker-time policy and read-only commissioning.
- [~] Document local AI installation, model selection and benchmark results.
- [~] Document news providers, permissions and source limitations.
- [x] Document forecast methodology and evaluation metrics.
- [x] Document trading decisions and risk controls.
- [x] Document walk-forward methodology and leakage safeguards.
- [x] Document demo order lifecycle and emergency stop.
- [x] Document Supervisor operation and operator-assisted workflow.
- [x] Document API and dashboard operation.
- [~] Document Windows installation, updates and troubleshooting.
- [~] Document backup and recovery.
- [x] Maintain operator runbooks and acceptance checklists.
- [x] Prepare release notes, versioning and known-issues list.
- [n] Build and verify release package.
- [!] Complete final release acceptance and sign-off.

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
- [x] Complete source-to-requirement reconciliation for all checklist items. The new manual does not close this work.
- [x] Produce the exact API/event, database schema, agent implementation and operations references listed in the developer manual.

**Checklist count snapshot at this documentation pass:** 52 verified complete, 7 in progress, 1 blocked and 264 not yet audited. These are checkbox counts only; they are not a project completion percentage. Existing Agent 05–10 and Supervisor source/tests require individual evidence review before any status change.

**Repository baseline:** manual initially inspected commit `dd2f529af24c9a85f2f012bf21c759b9cfdce190`; CI run `52129209438` succeeded across Windows Python 3.11/3.12/3.13 quality jobs and PostgreSQL migration/integration. Subsequent documentation commits must have their own CI result checked before handoff sign-off.


## Additional source-derived handoff references — 2026-12-27

- [x] Add `docs/AGENT_IMPLEMENTATION_REFERENCE.md` with inspected public agent service entry points and linked tests (commit to be recorded in repository history).
- [x] Add `docs/API_AND_EVENT_CONTRACTS.md` with actual authenticated dashboard, Supervisor and AG-UI route inventory.
- [x] Add `docs/DATABASE_SCHEMA_REFERENCE.md` with ORM table inventory, persistence invariants and migration workflow.
- [~] Verify every public signature and API response schema against source during implementation changes; these references are baseline snapshots, not generated contracts.
- [~] Complete the full test-to-requirement traceability matrix and target-machine acceptance evidence.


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


## Phase 00 repository reconciliation — 2026-12-29

**Audited code baseline:** 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5 (main). The 36 commits between this code baseline and the prior Agent 04 code/CI baseline 62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3 are documentation-only; no application, test, migration or workflow source changed in that range.

### Verified repository facts
- Recursive Git tree: 243 paths; 116 under app/; 47 Python test files; 10 Alembic migration files; 40 documentation files; 13 scripts; one CI workflow. Tree response was not truncated.
- Ten agent namespaces (01–10), local LLM adapter, MT5 read-only and execution adapters, PostgreSQL data layer, persisted FSM/queue, Agent Workspace/Supervisor and dashboard modules are present.
- The ten Alembic revisions form one linear chain: 0001_m2 → 0002_m3_bar_fields → 0003_broker_time_metadata → 0004_quant_feature_immutability → 0005_risk_approval_tokens → 0006_daily_risk_state → 0007_forecast_provenance → 0008_instrument_contract_history → 0009_audit_append_only → 0010_news_assessment_immutable.
- .env.example contains placeholders rather than populated credentials; .gitignore excludes .env, key files, secrets directories, virtual environments, databases and generated/model artifacts. This is not a substitute for a full secret-history scan.
- Package metadata requires Python 3.11–3.13. CI installs dev/workspace extras, runs pytest, dashboard JS syntax, Ruff lint/format and strict mypy on Windows 3.11/3.12/3.13, plus Alembic upgrade and PostgreSQL integration on PostgreSQL 17.
- Current code CI evidence before documentation-only changes: run 52128938700, commit 62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3: each Windows version 475 passed / 16 skipped; PostgreSQL integration 16 passed; Ruff lint/format, strict mypy (65 source files) and dashboard JS passed.
- Final docs/CI run for audited branch: 52392646352, commit 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5: all four jobs succeeded. GitHub run metadata did not expose per-job pytest counts, so the counts above are attributed only to run 52128938700.

### Source/test reconciliation highlights
- Agents 05–10, Supervisor and dashboard have implementation modules and focused tests. The checklist distinguishes implemented/tested slices from partial integration and absent features; it does not treat file presence alone as acceptance.
- Agent 05 includes baseline/statistical forecasts, local scenario forecasting, immutable forecast persistence and calibration evaluation (Brier/log loss/ECE). It does not yet demonstrate that ML/DL/local-model methods outperform baselines out of sample; news fusion, drift monitoring and target hardware quality remain open.
- Agent 06 provides deterministic multi-timeframe BUY/SELL/HOLD/NO_TRADE, proposal construction, freshness/consistency gates and an LLM explainer that cannot override the deterministic action. Full Agent 04 news fusion and calibrated signal confidence remain open.
- Agent 09 provides content-addressed research artifacts, provenance/cutoff validation and candidate lifecycle gates. Broad error attribution, recurring-pattern mining and full per-agent performance reporting remain open.
- Agent 10 provides chronological walk-forward replay, sequential freeze-before-score, sealed final holdout, source-bar hash validation and a cost-aware bar simulator (spread, slippage, commission and swap). The agreed $100 reference run, full broker execution realism, version-comparison suite and resource benchmarks remain open.
- Agent 08 provides Decimal/broker-aware risk sizing, daily equity baseline, exposure/margin/pending-order checks and payload-bound single-use approvals. Cross-symbol correlation policy and concurrency/target-account acceptance remain partial.
- Agent 07 has a one-shot demo execution service, risk-token consumption, MT5 preflight/OrderCheck, protective-stop verification and ambiguous-outcome no-retry behavior. It is not authorized for activation; target demo commissioning, full reconciliation and modification/management lifecycle remain open.
- Supervisor reviews are structured, linked, append-only and human-gated; the full ten-agent scheduler/dependency graph and resource/cancellation controls are not yet complete.
- Dashboard has authenticated local routes, CSRF/session controls, loopback restrictions, overview/query services and JavaScript syntax validation. It is not a complete trading terminal UI; several charts, workflow screens and streaming controls are absent.
- The checked-in scripts directory contains 13 operational scripts for MT5 read-only, news, quant/forecast reports, password hashing and workspace startup. It does not contain a full Windows installer/updater/service manager or backup/restore manager.

### Repository governance and documentation findings
- main is the default branch and is the only branch containing the latest source. The branch listing contains three stale non-archive branches (feature/agent05-agent06-ichimoku, feature/m4-agent03-transaction-isolation, docs/master-supervisor-and-assisted-trading) and four explicitly named archival branches. All seven compare as zero commits ahead of main; no unique commits were found on them. The stale references remain a cleanup item because this connector cannot delete branch refs.
- Draft PR #2 remains open and targets docs/master-supervisor-and-assisted-trading, not main; its head is feature/agent05-agent06-ichimoku. Both refs are behind current main. Do not merge this PR as-is; operator decision is required to close it.
- GitHub branch metadata reports main.protected=false. The available integration cannot inspect or configure branch protection/rulesets; enable required status checks and review policy in GitHub settings if desired.
- Repository visibility is public and the repository metadata reports no license. pyproject.toml calls the project proprietary. Add an explicit LICENSE or a clear no-license policy before inviting external contributions or redistribution.
- CI push triggers have been narrowed to main; pull-request and manual dispatch triggers remain.
- The master specification's Ollama-candidate row conflicted with the later approved Unsloth Desktop/Studio decision. The current master spec is corrected; earlier Ollama references in the implementation plan are retained as historical and explicitly superseded by decision B.83.
- README still correctly describes M4 as in progress. Agent 05–10 source presence does not supersede milestone authorization or target acceptance.

### External/target evidence that remains open
- Actual Windows 11 MT5 terminal path, demo login/server, broker symbols/contracts, history coverage, reconnect/restart and broker-time commissioning.
- Actual Unsloth installation/model identity, resource/latency profile, Persian/English quality and forecast/news evaluation.
- Operator approval of each news provider's terms, rate limits and production use.
- Independent Agent 05/06 out-of-sample acceptance, Agent 08 target-account risk acceptance and explicit Agent 07 demo-execution authorization.
- Windows installer/update/rollback and isolated database/config/model restore.
- Full security/dependency vulnerability scan, long-duration stability and target hardware performance benchmark.
- GitHub stale-branch/PR cleanup, branch protection configuration and license decision.

**Status interpretation:** source-level tasks are checked only where code and focused tests support the stated behavior. Partial integration is marked [~]; absent source is marked [n]; external approvals/target commissioning are marked [!]. The project is not release-ready, and no live-money trading is authorized.


## 18. Phase 01 — Core foundation and persistence

**Evidence baseline:** commit `29301abd4841a42564d669c95be70e5af55d794d`; [CI run 52453709172](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52453709172). All four jobs passed.

- [x] Verify clean dependency installation and supported Windows Python 3.11, 3.12 and 3.13 test matrix.
- [x] Add focused validation tests for local LLM and PostgreSQL connection-pool settings.
- [x] Apply `DATABASE_POOL_SIZE` and `DATABASE_MAX_OVERFLOW` from environment to SQLAlchemy engine creation.
- [x] Verify loopback binding, loopback PostgreSQL restriction and fail-closed demo-only safety configuration.
- [x] Verify immutable/versioned agent contracts and UTC/provenance validation.
- [x] Verify persisted FSM checkpoints, allowed transitions and optimistic concurrency.
- [x] Harden durable queue idempotent enqueue, UTC timestamps, positive leases and job-envelope validation.
- [x] Verify retry, lease expiry and orphaned running-job reclamation.
- [x] Implement deterministic in-process interval scheduling backed by durable PostgreSQL jobs; Redis remains unnecessary in v1.
- [x] Verify scheduler coalescing, stable slot idempotency and repeat-tick behavior.
- [x] Verify PostgreSQL `FOR UPDATE SKIP LOCKED` prevents two workers claiming the same locked job.
- [x] Verify clean Alembic upgrade to `0010_news_assessment_immutable`.
- [x] Verify Unit-of-Work commit/rollback, append-only protections and point-in-time/snapshot invariants.
- [x] Include Phase 01 core settings, database, repository, scheduler and test scopes in CI Ruff/mypy gates.
- [x] Update phase roadmap, database/schema references, architecture and operations runbook.

**Explicitly not claimed by Phase 01:** background worker hosting, cooperative cancellation of already-running work, cross-agent scheduling/dependency graph, claim-attempt fencing/heartbeat before concurrent long-running workers, target-PC PostgreSQL backup/restore and MT5/Unsloth commissioning remain later-phase or operator acceptance tasks. A queue lease is a reclaim timeout, not a hard job execution deadline.


## 19. Phase 02 — MT5 read-only data bridge (source-level)

- [x] Correct MT5 bar/tick epoch normalization to canonical UTC and pass UTC-aware date bounds to MT5.
- [x] Make broker-local timezone an explicit validated IANA display/provenance setting; never use it as an epoch offset.
- [x] Exclude MT5 bar index zero/current candle from range and maximum-history reads; start maximum-history retrieval at index one.
- [x] Capture actual terminal/data paths, terminal build/version, Python package version and max-bars setting.
- [x] Expose authenticated read-only terminal diagnostics and account metrics over loopback GET routes.
- [x] Make history synchronization fetch all requested symbol/timeframe pairs before one atomic persistence phase.
- [x] Add dry-run-first append-only repair of legacy shifted MT5 bars and quote ticks with corrected UTC records and immutable supersession markers.
- [x] Exclude superseded legacy keys from point-in-time, dashboard, latest-quote and CSV consumers.
- [x] Include MT5 source, tests and operator scripts in Ruff, formatting and strict mypy CI scopes.
- [~] Trading-session weekday windows remain unavailable through a documented stable Python binding; gap candidates remain advisory until an approved calendar exists.
- [!] Target Windows 11 MT5 terminal/account commissioning, actual broker symbol/contract validation, history coverage, UTC-vs-terminal comparison, legacy repair review and restart/failure acceptance remain operator gates.

**Evidence:** code baseline `fc76faea8b967058559e853021495a69f3b748dc`; CI run 52460492119; 509 passed/17 skipped on Python 3.11–3.13; 17 PostgreSQL integration tests passed.

**Safety:** The bridge is strictly read-only. No broker order method or endpoint was added.
