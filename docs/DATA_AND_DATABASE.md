# Data Architecture & Database Design

## 1. Data domains

1. Market: instruments, broker specifications, ticks, bars, quotes and sessions.
2. News: sources, articles, publication/ingestion timestamps, entities and analysis.
3. Analytics: features, regimes, levels and indicator versions.
4. Forecasts: forecast values, intervals, calibration metadata and model versions.
5. Decisions: proposals, abstentions, evidence and strategy versions.
6. Risk: approvals, rejections, exposure snapshots and limit state.
7. Trading: orders, deals, positions, commissions, swaps and reconciliation.
8. Research: hypotheses, sources, experiments, candidate versions and knowledge base.
9. Evaluation: dataset snapshots, walk-forward folds, frozen predictions, metrics and reports.
10. Operations: jobs, health checks, audit events and configuration versions.

## 2. Core tables (logical schema)

- `instruments`: internal symbol, broker symbol, asset class, quote/base currency, contract size, tick size/value, digits, volume min/max/step, stops/freeze levels, trading sessions and effective dates.
- `market_ticks`: instrument_id, event_time_utc, received_at_utc, bid, ask, last, volume fields, source and quality flags.
- `market_bars`: instrument_id, timeframe, open_time_utc, available_at_utc, OHLC, volume fields, spread and source.
- `news_sources`: source identity, reliability metadata, provider and terms reference.
- `news_articles`: source_id, external_id/hash, published_at_utc, ingested_at_utc, corrected_at_utc, language, URL/reference, content hash and status.
- `news_assessments`: article_id, model_version, instrument relevance, sentiment, impact, horizon, uncertainty and evidence.
- `feature_sets`: instrument, timeframe, as_of_utc, feature_version, data_snapshot_id and values.
- `forecasts`: instrument, horizon, issued_at_utc, target_time, forecast values/quantiles, calibration version and model version.
- `trade_proposals`: decision, proposal hash, side, entry, SL, TP, expiry, rationale and source references.
- `risk_decisions`: proposal hash, approval state, size, risk amount, reason codes, token hash and expiry.
- `orders`: client idempotency key, broker ticket, proposal/risk references, request/response and state.
- `deals` / `positions`: fills, prices, costs, realized/unrealized P&L and lifecycle timestamps.
- `strategy_versions` / `model_versions`: immutable artifact references, parameters, hashes, status and parent version.
- `experiments`: hypothesis, dataset version, folds, parameters, code commit and outcome.
- `evaluation_runs`: protocol version, data range, holdout designation, seed, cost model and status.
- `frozen_predictions`: timestamped predictions/decisions written before actual outcome reveal.
- `audit_events`: actor, event type, correlation ID, timestamp and redacted structured payload.

Use migrations and foreign keys. Add indexes for instrument/time, event timestamps, correlation IDs and status. Use Timescale hypertables for high-volume time-series tables if the selected deployment supports them reliably.

## 3. Point-in-time access

Do not expose unrestricted historical tables to agents during simulation. Implement a `PointInTimeDataService` with an explicit `as_of_utc` argument. All queries must enforce both event time and availability time:
- Market records are visible only if event and availability timestamps are <= as_of. Bar records additionally require an explicit `bar_status=closed` provenance marker in both observed and replay reads; tick snapshots retain ordinary observed-time visibility. Legacy unclassified bars stay out of Agent 2 until a closed-bar re-sync appends a marked revision.
- News is visible only if it was published and ingested by as_of; apply the configured availability policy consistently.
- Derived features must record source snapshot and computation version.
- Corrected data must not rewrite what the simulation knew historically; preserve revisions.

The backtest runner supplies a read-only capability scoped to one evaluation fold and as-of timestamp. Agents must not receive database credentials or raw unrestricted connections.

## 4. Data quality

Validate timestamp monotonicity, duplicates, missing intervals, impossible OHLC values, crossed/invalid quotes, stale feed, unit consistency, symbol mapping and contract metadata. Store quality flags; never silently repair without provenance.

## 5. Retention and privacy

Define configurable retention for raw ticks/news and derived data. Store article references/hashes when full-text retention is not licensed. Never store broker passwords or secrets in these tables. Redact personal data from logs.

## 6. Reproducibility

Every experiment and report must reference immutable market-data snapshot IDs, news snapshot IDs, feature code version, model artifact hash, strategy version, broker cost assumptions and random seed.

## 7. Operator-approved v1 database and queue decision (D2)

- Native PostgreSQL is the required v1 database and persistence layer.
- Implement the durable job/event queue using PostgreSQL and use an in-process scheduler. Redis is not a v1 dependency and must not be required by installation, runtime health checks, tests or documentation.
- TimescaleDB is optional. Consider it only after identifying a concrete workload need and verifying a reliable Windows deployment/upgrade path; the system must operate on PostgreSQL without it.
- Keep data access behind repository/service interfaces; agent business logic must not depend on database-specific details. Use versioned migrations and tested backup/restore procedures.

## 8. Supervisory and interim-analysis data domains

Add append-only, versioned records for `decision_snapshots`, `supervisor_reviews`, `supervisor_findings`, `supervisor_recommendations`, `supervisor_candidate_evaluations`, `manual_analyst_sessions`, `manual_analyst_outcomes` and `supervisor_approvals`. Decision snapshots and pre-outcome reviews must be immutable and hashed before outcome reveal. Post-outcome assessments append later evidence without rewriting the original packet. Store as-of boundaries, source snapshot IDs, agent/model/prompt/strategy/configuration versions, evidence references, review stage, confidence, sample size and content hashes. Human approvals bind to an exact candidate hash and retain rollback references.

The supervisor receives read-only, capability-scoped evidence; it cannot write active strategies, risk limits, orders or registry aliases. Preserve strict separation between pre-outcome inputs and post-outcome labels. Do not store broker credentials or unnecessary account identifiers. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).


## 9. M2 implementation record (2026-12-21)

M2 introduces the first executable persistence layer:
- Native PostgreSQL with psycopg 3 is mandatory; TimescaleDB and Redis remain unnecessary for v1.
- Alembic revision `0001_m2` creates the initial domain schema. Migrations require `DATABASE_URL`; do not run them against a production database without a verified backup.
- SQLAlchemy repositories and `SqlAlchemyUnitOfWork` isolate persistence from agent logic.
- `cycle_checkpoints` implements M1's versioned checkpoint storage contract. The in-memory checkpoint adapter remains test-only.
- `durable_jobs` provides idempotent enqueue and transaction-scoped worker claiming with `FOR UPDATE SKIP LOCKED`.
- Market records and news article revisions are append-only and carry separate event/publication and availability/ingestion timestamps.
- `PointInTimeDataService` exposes the latest revision that was both event-visible and available by the supplied UTC `as_of_utc`. It is read-only and is the intended historical-data boundary for later backtesting.
- `dataset_snapshots` store a canonical query specification and member manifest with SHA-256; database triggers reject updates/deletes for selected immutable records.
- Full-text news retention remains governed by source licensing; records may retain references and content hashes instead.

### Local migration commands (PowerShell)

```powershell
python -m pip install -e ".[dev]"
$env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/ai_trading_system"
alembic upgrade head
alembic current
```

Replace the connection values locally; never commit credentials. Before applying a migration to an existing installation, take and verify a PostgreSQL backup. PostgreSQL setup, backup/restore and Windows target-machine behavior are not validated by CI alone.


## 10. M3 MT5 history ingestion

The read-only MT5 adapter uses `copy_rates_from_pos` with a bounded maximum request (default 1,000,000 bars; hard ceiling 2,000,000) to retrieve the oldest-to-newest history exposed by the running terminal for each symbol/timeframe. It also reads the terminal's `maxbars` value when available. `HistoryBatch.limit_reached` is a warning that the request or terminal cap may have truncated the sample; it is not proof that the broker has no older data.

The `ingest_available_history` service persists broker contract metadata and all returned bars. Market bars use deterministic broker/symbol/timeframe/open-time keys and immutable append-only revisions. A repeated identical closed bar is counted as a duplicate; a changed bar or a legacy unclassified row receives a new revision number, never an in-place update. PostgreSQL and SQLite use bounded `ON CONFLICT DO NOTHING` inserts so concurrent duplicate attempts do not overwrite existing history. Bars carrying any adapter quality flag (invalid OHLC, non-positive prices, negative volume or negative spread) are rejected and counted rather than persisted into canonical history. The adapter retains the flags in its returned batch and the ingestion report exposes the flagged/rejected counts; no source values are silently repaired. The M3 follow-up migration adds nullable `tick_volume` and `spread_points` fields so the adapter does not discard MT5 bar provenance; the existing `volume` field stores MT5 real volume. The history-sync command also persists one quote snapshot per symbol using its event timestamp and ingestion timestamp. Stale quotes are retained with a `STALE_QUOTE` quality flag; future-dated quotes are rejected. The caller owns the database transaction and commits each symbol/timeframe separately.

The ingestion adapter excludes the currently forming candle and marks persisted bars with `source_metadata.bar_status=closed`. If a previously stored legacy row has no closed-state marker, the next successful closed-bar sync appends a reconciliation revision even when its OHLCV values are unchanged. If values differ, it appends a broker-correction revision. Earlier rows remain immutable and inspectable. Both point-in-time policies exclude unclassified legacy bars. `bar_close_replay` selects the earliest explicitly closed revision under its synthetic candle-close boundary, avoiding known pre-close snapshots and later corrections in historical replay. `observed` selects the latest explicitly closed revision actually available by the requested as-of time. Legacy bars become visible to Agent 2 only after a successful re-sync appends a closed revision.\n\nThe ingestion report includes:
- requested and terminal maximum bar limits;
- returned, inserted, revised, duplicate and rejected bar counts;
- oldest and newest UTC bar-open timestamps;
- count of bars carrying quality flags;
- candidate gaps based on the timeframe interval.

Gap candidates are deliberately not auto-filled or automatically called errors because weekends, holidays, sessions and broker-specific trading schedules can create legitimate gaps. The M3 service does not infer a market calendar.

### Agent 01 collection-run audit lifecycle

The MT5 history collector writes lifecycle records to the existing append-only `audit_events` table using a separate SQLAlchemy session factory bound to the same database. The `market_data.collection.started` record is committed before the first broker request; failure to persist that start record prevents broker I/O. Fetch and persistence failures append `market_data.collection.failed` with a safe phase and exception type only. A successful persistence savepoint appends `market_data.collection.staged`; this event is explicitly not a commit.

The caller retains ownership of the market-data transaction. SQLAlchemy session outcome hooks append `market_data.collection.committed` or `market_data.collection.rolled_back` through the independent audit session after the outer transaction outcome. A failure to append the outcome is logged separately and must not reverse or misreport an already completed caller commit. Audit payloads must not contain exception messages, credentials, account identifiers or broker secrets. Migration revision `0009_audit_append_only` (file `0009_market_data_audit_append_only.py`) adds database-level UPDATE/DELETE protection to `audit_events`.

### Maximum-history limitation

MT5 Python history is limited by the history currently exposed by the terminal and its **Max. bars in chart** setting. Set that option to the largest supported value/Unlimited in MT5, restart the terminal if needed, and rerun the doctor/history sync. If the returned count reaches either the configured request cap or terminal limit, the report marks `limit_reached=true`. No external price source is merged into MT5 data.


### CSV export

`export_bars_csv` streams persisted bars in chronological order to an atomic CSV file; it does not load the full query result into memory. The export preserves event/availability timestamps, OHLC, real volume, tick volume, spread points, source and quality flags. Existing files are not overwritten unless the operator explicitly opts in. CSV export reads PostgreSQL only and does not require an active MT5 terminal.


## 11. Agent 2 quantitative feature persistence (code-level acceptance verified)

The current Agent 2 implementation uses feature version `quant-v5`. Its deterministic calculations include Wilder-smoothed RSI, ATR and ADX/+DI/-DI, moving averages/MACD, Bollinger bands, realized volatility, point-in-time Ichimoku cloud values, confirmed swing pivots, market-structure classification, and breakout/fakeout candidates. All supplied bars must be UTC-aware, strictly ordered and unique. Bars whose nominal close is later than `as_of_utc` are excluded before closed-bar quality validation; forming candles never enter the feature snapshot.

`QuantAnalysisService.analyze_and_persist` stores a `FeatureSet` linked to a `DatasetSnapshot`. The snapshot manifest contains stable record identities and canonical content hashes; the snapshot hash covers the query specification and manifest. Repeated identical requests reuse the existing snapshot and feature row. Reusing an identity with changed source data or changed feature output fails closed. Migration `0004_quant_feature_immutability` adds a unique feature identity and PostgreSQL append-only trigger.

Data-quality status distinguishes missing-bar candidates, irregular cadence and stale latest bars. Session closures are not yet classified by an authoritative market calendar, so gap counts are advisory; stale and irregular cadence prevent local-LLM scenario forecasting. A clean CI result does not replace broker-terminal validation or complete M4 acceptance: Agents 1, 3 and 4 remain separate work items.


## 12. Agent 3 approved feed registry and batch collection

Agent 3 loads `config/news_sources.toml` using the Python standard-library TOML parser. Enabled feeds must use HTTPS, an exact host allowlist and a non-empty terms reference. The initial free-source registry includes Federal Reserve, ECB, BLS, EIA and Bank of Japan feeds. Source metadata records source kind, access mode, primary-source basis and the fact that numerical reliability remains uncalibrated.

`NewsCollectorRunner` processes enabled feeds independently using per-source savepoints. It completes all network fetches and parsing before the first database write; fetch/parse failures are isolated to the affected source, while persistence and unexpected programming failures are audited and propagated. Only explicitly transient transport/HTTP failures are retried, with bounded exponential backoff and `Retry-After` support. A per-host minimum interval is enforced within the runner instance. The runner does not commit; the caller owns the transaction. `python -m scripts.news_collect` performs one collection pass and is suitable for Windows Task Scheduler.

Forex Factory is recorded as `manual_reference_only`, disabled and without an automated feed URL. The collector rejects attempts to fetch it. This avoids scraping or redistributing calendar content without a verified permitted access route. The initial registry is a reviewed starter set, not a claim of exhaustive global coverage. Source reliability scores are explicitly uncalibrated.

`load_news_source_health` projects each source's latest lifecycle state from append-only audit history. Its `limit` is applied per source using a partitioned row-number query, so a high-volume feed cannot consume a global history window and hide quieter sources. Status distinguishes `in_progress`, `degraded`, `healthy` and `rolled_back`; the projection is read-only and does not mutate feed state.


## 13. Agent 4 source provenance and reliability calibration guard

Agent 4 receives a sanitized source context (provider, source kind, trust basis and calibration state) as metadata separate from the article text. The local-model adapter labels this context as metadata, not evidence. Exact evidence-span validation continues to check substrings only against the original article summary.

The model-generated numeric source-reliability estimate is not trusted as calibrated data. Until enough historical outcomes exist to calibrate sources, Agent 4 stores a neutral `0.5` and sets `source_reliability_calibrated=false`; the categorical `source_trust_basis` and source-metadata SHA-256 are stored separately. Existing assessments are reused only when both model version and source-metadata hash match. A source-registry change therefore creates a new append-only assessment instead of silently reusing stale provenance.


## 14. Versioned Agent 3 → Agent 4 article-content contract

Agent 3 now writes immutable article revisions with `NewsArticleContentV2`:
- `schema_version = "2.0"`, plus the exact `article_key` and `revision_no`;
- normalized `title` and `summary`, canonical HTTPS `url`, `language` and `published_at_utc`;
- a frozen `source_context` containing source key, provider, terms reference, source kind, access mode, trust basis and reliability-calibration status.

The v2 `content_hash` is SHA-256 over canonical JSON of the article text, article metadata and frozen source context (excluding only the row identity fields). Therefore a metadata-only correction—such as a changed article URL/publication timestamp or source terms/trust configuration—creates a new immutable revision even when title and summary are unchanged. Ingestion time is intentionally excluded so repeated polling of unchanged content remains idempotent.

Agent 4 validates the v2 contract, checks its article identity and metadata against the immutable `NewsArticleRevision` row, recomputes the full canonical hash, and uses the frozen source context for analysis/cache identity. Changes to the mutable current `NewsSource` row cannot rewrite the trust/terms context of an older v2 revision. All integrity checks happen before cache lookup. Unsupported versions, mismatched identity/metadata and hash mismatches fail closed.

Backward compatibility is deliberate: explicit v1 payloads and legacy JSON payloads containing only title and summary remain readable with the historical title/newline/summary hash and current-source metadata fallback. Their original source-provenance history cannot be reconstructed retroactively. New Agent 3 writes always use v2. `NewsIntelligence` assessment output remains schema version v1; unsupported model output versions are rejected. Model version and per-revision source-metadata hash remain separate cache dimensions.

Automated acceptance covers v2 serialization and full metadata/provenance hashing, unsupported-version rejection, mismatched identity/metadata rejection, legacy-v1 reads, immutable source-context cache behavior, successful analysis/cache reuse, transient-model restart recovery and point-in-time article corrections. The collector records `news.feed.started` before network I/O, `news.feed.failed` for safe failure metadata, `news.feed.staged` after caller-transaction persistence, and `news.feed.committed` or `news.feed.rolled_back` only after the caller's outer transaction ends. These events are written through an independent session and stored in append-only `audit_events`; start-audit failure prevents network access, and outcome-audit failure never masks a completed data commit/rollback. The read-only `load_news_source_health` projection derives source status and consecutive failures from this history. The production CLI supplies its Session Factory as the audit factory. This is code-level validation; it does not replace target local-model or MT5 commissioning.


## 15. MT5 history batch validation boundary

The read-only MT5 adapter returns a bounded `HistoryBatch`; the persistence bridge does not trust only the adapter's type annotation. `_validate_history_batch` is called both immediately after the broker fetch and again immediately before persistence. It checks:
- requested symbol equals broker metadata symbol and batch instrument;
- requested timeframe equals batch timeframe and every bar timeframe;
- the batch's requested/terminal limits are valid and returned bar count does not exceed the request;
- each bar instrument matches the batch;
- event/open and availability timestamps are UTC-aware and the open time is not later than its availability time;
- bar rows are strictly chronological and have no duplicate open timestamps.

A failure raises before symbol metadata or market bars are written. The collector fetches every requested symbol/timeframe pair before beginning persistence and wraps the complete multi-pair persistence phase in one savepoint. The caller owns the outer transaction and its final outcome.

### History-depth limitation

Current history retrieval is bounded by both the caller's `max_bars` and the terminal's `maxbars` setting. `HistoryBatch.limit_reached` reports when either bound is reached; it does not claim that all broker-available history was fetched. There is not yet a multi-request paging loop that overrides or pages beyond the terminal's configured history window. The actual Alpari terminal's Max bars setting and historical coverage must be measured during target-Windows commissioning.

Point-in-time broker contract specifications are not taken from the mutable `Instrument.contract_spec` snapshot. Use the append-only `instrument_contract_revisions` history and `get_instrument_contract_as_of` described in Section 16.

CI evidence for history-boundary validation: [run 52077202781](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52077202781), commit `e58340c61771af7b469fe014e3df5b194b461f65`; 416 tests passed with 10 PostgreSQL-only skips on each Windows Python version; the dedicated PostgreSQL migration/integration job passed.


## 16. Point-in-time broker contract specification history

`Instrument.contract_spec` remains the current convenience snapshot for compatibility. It is not a historical source of truth because `persist_symbol_metadata` updates it when broker metadata changes. The authoritative point-in-time history is `instrument_contract_revisions` (ORM model `InstrumentContractRevision`), introduced by Alembic Migration `0008_instrument_contract_history`.

Each observation stores the instrument FK, monotonic per-instrument revision number, broker symbol, base/quote currency, contract-spec JSON, SHA-256 of canonical metadata, `observed_at_utc`, `recorded_at_utc` and source. The PostgreSQL table has unique instrument/revision and instrument/observation-time constraints, a point-in-time index and an append-only trigger rejecting UPDATE/DELETE. New observations must have UTC-aware timestamps; changed metadata must be observed strictly after the prior revision. Identical metadata is idempotent and does not create a new revision.

Use `get_instrument_contract_as_of(session, internal_symbol, as_of_utc=...)` to retrieve the latest contract specification observed no later than the requested UTC boundary. This is a knowledge-time boundary (when this system observed the broker specification), not a claim about the broker's exact effective time.

### Legacy migration semantics

Existing `instruments` rows are backfilled as one `migration_snapshot` at `CURRENT_TIMESTAMP` during Migration 0008. They are not backdated to `Instrument.effective_from_utc`, because the old implementation updated `contract_spec` in place and cannot prove when earlier changes occurred. These backfill rows have `contract_sha256 = NULL`; runtime hash comparison recomputes the canonical hash from their stored fields. Pre-migration contract changes are unrecoverable and must not be invented in historical backtests.

CI evidence: [run 52076077031](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076077031), commit `4647d7fa21503861ba221eeb3e21e1cd983cf795`; 407 tests passed and 10 PostgreSQL-only tests skipped on each Windows Python version; the dedicated PostgreSQL migration/append-only integration job passed.


## 17. MT5 read-only terminal lifecycle

`Mt5ReadOnlyClient` now tracks two distinct states: terminal initialization and verified Demo-account connectivity. A repeated `connect()` while connected rechecks the account identity without calling terminal initialization again. Every public read revalidates the account snapshot; a failed read/guard check invalidates the verified-connected state.

Shutdown is retryable. `close()` clears the verified-connected state before calling the MT5 shutdown API. If shutdown raises, the client retains its initialized state so a later `close()` can retry cleanup. A false or exceptional initialization result also attempts shutdown and retains retryable state if cleanup fails. If account verification fails during connection and cleanup also fails, the original safety exception remains primary, with the shutdown failure chained as its cause. When a context-managed operation already has a primary exception, a cleanup failure is attached as an exception note rather than masking the primary failure.

The client remains read-only and Demo identity enforcement is unchanged. This code-level lifecycle coverage does not replace commissioning on the actual Windows/Alpari terminal, including executable path discovery, terminal restart, broker disconnect/reconnect, and real shutdown behavior.

CI evidence: [run 52076817854](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52076817854), commit `36b0cc88ffafe32cd42fb4f200a3c69012fcebc6`; 412 tests passed and 10 PostgreSQL-only tests skipped on each Windows Python version; dedicated PostgreSQL migration/integration passed.


## 18. History ordering and UTC fault-injection acceptance

The history persistence boundary is tested independently of the MT5 adapter normalizer. It rejects reversed bar order, duplicate open timestamps, non-UTC event/availability timestamps, mismatched instrument/timeframe identities, and a `HistoryBatch.requested_max_bars` value that differs from the collector's request. The failure tests assert that no instrument or market-record rows are written before validation succeeds.

This complements adapter-level tests for duplicate timestamps, malformed/non-finite OHLC values, live-candle exclusion, stale/future quotes, terminal/request limits and broker-time provenance. CI run [52077202781](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52077202781), commit `e58340c61771af7b469fe014e3df5b194b461f65`, passed 416 tests with 10 PostgreSQL-only skips on each Windows Python version; the dedicated PostgreSQL migration/integration job passed.


## 19. Agent 01 collection telemetry, durable audit and transaction semantics

Each `MarketDataCollector.collect` invocation receives a generated `collection_run_id`. Structured logs emit:
- `market_data_collection_started`: requested symbols/timeframes, max-bars limit, pair count and UTC start time;
- `market_data_collection_failed`: the same correlation ID, failure phase (`fetch` or `persist`), completed/fetched/persisted pair counts, elapsed time and exception traceback;
- `market_data_collection_staged`: UTC finish time, elapsed time and aggregate inserted/revised/duplicate/rejected/quality/gap/limit metrics.

Each returned `HistoryIngestionReport` carries the shared run ID, UTC start/finish times and duration. The success event is deliberately named **staged**: `MarketDataCollector` does not commit the caller's transaction and therefore cannot truthfully claim that the bars are durable yet.

The collector writes lifecycle events to the existing append-only `audit_events` table through an independent SQLAlchemy session factory:
- `market_data.collection.started` is committed before the first broker request; if it cannot be written, broker I/O does not begin.
- Fetch and persistence failures append `market_data.collection.failed` with safe phase and exception-type metadata only.
- Successful persistence appends `market_data.collection.staged`; this is not a commit.
- The caller's final `committed` or `rolled_back` outcome is appended only after the outer transaction ends. An implicit rollback caused by `Session.close()` is also recognized as rollback.
- Outcome-audit failures are logged separately and do not reverse or misreport an already completed caller transaction.

The collector fetches all requested symbol/timeframe batches before beginning persistence. It wraps the complete multi-pair persistence phase in one SQLAlchemy nested transaction/savepoint. If a later pair fails after an earlier pair has written rows, the savepoint rolls back all rows from that collection attempt. The caller retains the outer transaction; no broker/network request is made while the persistence savepoint is active.

Audit payloads must not contain exception messages, credentials, account identifiers or broker secrets. Migration `0009_market_data_audit_append_only` adds database-level UPDATE/DELETE protection to `audit_events`. A single listener set per SQLAlchemy Session tracks pending outcomes across reuse without accumulating callbacks.

CI evidence for the durable audit lifecycle: [run 52080895839](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52080895839), commit `e96144a4ad6f12d2ce8a428336c824eec2ecf53d`; 425 tests passed and 12 PostgreSQL-only skips on each Windows Python version; PostgreSQL migration/integration completed 12 tests. Target-terminal behavior remains a separate commissioning requirement.


## 20. Agent 02 snapshot manifest and point-in-time identity

New Agent 02 snapshots include query-spec `manifest_version=market-member-v1` and use the shared `market_record_snapshot_member` manifest representation. The manifest version is part of snapshot identity; do not silently change member encoding under an existing snapshot key. Snapshot content hashes cover the as-of boundary, query specification and ordered member manifest. Verification recomputes the stored snapshot hash and fails closed if the query or members have changed.

For compatibility, Agent 06 revalidation passes the stored manifest version back into Agent 02. A pre-versioned snapshot (no `manifest_version`) is reproduced using the legacy colon-delimited member ID and its original query-spec replay-delay value. New snapshots use the versioned shared member contract. Unsupported explicit manifest versions are rejected.

In observed availability mode, revisions are selected by their availability time at or before `as_of_utc`; replay delay is inactive and canonicalized to `0.0` in the snapshot query spec. In `bar_close_replay` mode, the configured replay delay is active and included in identity. Quantitative feature generation also checks nominal bar-close time before evaluating quality flags, so a forming bar is excluded rather than allowed to invalidate the as-of analysis.

Current feature calculation version: `quant-v5`. This is separate from the snapshot member-manifest version. The current report script imports `FEATURE_VERSION` rather than hardcoding a version string. The report's interpretation section explains Ichimoku cloud/Tenkan-Kijun/Chikou alignment, confirmed swing structure, breakout and fakeout candidates, ADX strength and data-quality warnings; these are descriptive diagnostics, not standalone trade instructions.


## 21. Agent 04 immutable assessment history and cache index

Migration 0010_news_assessment_immutable follows the existing 0009_audit_append_only migration. It attaches the shared PostgreSQL reject_immutable_row_mutation() trigger to news_assessments, rejecting both UPDATE and DELETE so each model assessment remains an immutable record tied to one news_article_revisions row.

The migration also creates ix_news_assessment_revision_model_created over (article_revision_id, model_version, created_at_utc, id). This supports Agent 04's cache lookup for the latest assessment of a specific immutable article revision and model version. The ORM model declares the same index.

Cache identity includes the article revision, model version and SHA-256 of the immutable source metadata snapshot. The persisted semantic contract is schema 1.1: relevance and materiality are required; confidence is derived as 1 minus uncertainty; event categories and impact horizons use controlled vocabularies; instrument tokens are syntax-validated and deduplicated without changing broker suffix case. Legacy schema 1.0 assessments are deliberately bypassed by the cache and recomputed under schema 1.1. Semantic scores remain marked uncalibrated. Before cache reuse, Agent 04 verifies the persisted article-content hash. An analyzed result is reusable only when it contains at least one nonblank evidence span and every span is an exact substring of the stored article summary. Missing or invalid evidence forces a fresh analysis attempt. Explicit llm_disabled abstentions remain cacheable; temporary model unavailability and invalid model output remain retryable and are not promoted to analyzed results.

PostgreSQL CI verifies the single migration chain, index creation and rejection of both assessment UPDATE and DELETE operations. It also exercises concurrent assessment requests and confirms one provider call and one persisted assessment. The model's source-reliability score remains neutral at 0.5 and uncalibrated until historical calibration evidence exists.


## 22. Phase 01 durable queue and in-process interval scheduler

The v1 queue remains PostgreSQL-only; Redis is not required. `DurableJobRepository` provides:
- idempotent enqueue keyed by a unique idempotency key, including recovery when concurrent inserts race on that key;
- JSON-object payload validation, bounded job/key lengths and UTC-aware availability timestamps;
- worker claims ordered by availability and row ID with PostgreSQL `FOR UPDATE SKIP LOCKED`;
- positive claim leases, monotonically increasing attempt counts, retry scheduling and reclaim of expired or orphaned running rows;
- completion/retry transitions that clear the lease.

`InProcessScheduler` in `app/orchestration/scheduler.py` registers interval definitions and exposes `run_due(now_utc=...)`. It materializes due work into the durable queue; it does not execute work or spawn a background thread. The host must register schedule definitions at startup and invoke the scheduler from its own service loop. Missed intervals are coalesced to the latest due slot to avoid a catch-up storm. The deterministic key `schedule:{schedule_id}:{slot}` makes repeated ticks and restarts idempotent.

Worker claims are transaction-scoped. A worker host should commit the claim promptly before performing long-running or external work; it must not hold the database row lock for the entire job. A lease expiry allows another worker to reclaim a stuck job, but it does not terminate the original process. Cooperative cancellation, worker supervision, dead-letter policy and end-to-end orchestration remain later integration work. **Before enabling concurrent long-running workers, add claim fencing (attempt/owner token checked atomically by complete/retry) and lease heartbeat.** The current queue lease permits stale-job reclamation but does not terminate the original worker, and current completion/retry calls do not yet prove that the caller owns the latest claim.

## 23. Runtime PostgreSQL connection pool configuration

`DatabasePoolSettings` parses `DATABASE_POOL_SIZE` (1–50, default 5) and `DATABASE_MAX_OVERFLOW` (0–100, default 5). Invalid, blank or out-of-range values fail startup instead of silently falling back. `build_engine` applies these settings to SQLAlchemy's pool. The operator API reads the explicitly supplied environment mapping; command-line entry points use the process environment after loading local `.env` configuration.
