# Database Schema and Persistence Reference

**Source baseline refreshed:** 29301abd4841a42564d669c95be70e5af55d794d  
**ORM source:** app/data/models.py  
**Migrations:** migrations/versions/  
**Database:** PostgreSQL is mandatory for v1.

> This is a navigational schema reference, not a generated ERD or a substitute for SQLAlchemy metadata. Exact columns, types, nullability, constraints, indexes and relationships must be read from app/data/models.py and the ordered Alembic migrations. Never modify an applied migration to change the live schema.

## 1. Persistence architecture

- app/data/db.py creates the SQLAlchemy Engine and Session factory and provides session_scope.
- app/data/models.py declares the ORM tables.
- app/data/repositories.py contains focused persistence operations.
- app/data/unit_of_work.py defines transaction ownership boundaries.
- app/data/point_in_time.py provides as-of market/news access.
- app/data/snapshots.py creates and verifies immutable dataset snapshots.
- app/data/quality.py holds data-quality validation.
- app/data/checkpoint_store.py persists orchestration checkpoints.
- app/data/queue.py is the durable queue boundary; app/data/repositories.py implements enqueue/claim/complete/retry.
- app/orchestration/scheduler.py materializes due interval slots into durable PostgreSQL jobs; it is not a worker daemon.
- Alembic configuration is in alembic.ini and migrations/env.py.

Agent business logic should use repositories/services and explicit session/transaction ownership. Do not mix network calls with open DB transactions.

## 2. ORM table inventory

The following model classes and table names were present in app/data/models.py at the inspected baseline.

| Model class | Table | Purpose |
|---|---|---|
| Instrument | instruments | Canonical internal instrument and current broker contract snapshot |
| InstrumentContractRevision | instrument_contract_revisions | Append-only broker contract observations and point-in-time contract metadata |
| MarketRecord | market_records | Quotes/bars/ticks with event and availability timestamps, source and quality flags |
| NewsSource | news_sources | Source identity, provider and terms/provenance metadata |
| NewsArticleRevision | news_article_revisions | Immutable article revisions with publication/ingestion timestamps and content hash |
| NewsAssessment | news_assessments | Immutable local-model assessment tied to article revision/model |
| DatasetSnapshot | dataset_snapshots | Immutable as-of query specification, member manifest and snapshot hash |
| FeatureSet | feature_sets | Versioned feature values tied to a source snapshot |
| Forecast | forecasts | Forecast payload, model/horizon/time and feature/snapshot provenance |
| TradeProposalRecord | trade_proposals | Proposal payload, correlation identity and proposal hash |
| RiskDecisionRecord | risk_decisions | Approval/rejection, reason codes and payload |
| DailyRiskState | daily_risk_states | Account/day opening, peak and last equity/balance state |
| RiskApprovalToken | risk_approval_tokens | Hashed, expiring, single-use risk approval binding |
| TradingEvent | trading_events | Idempotent execution lifecycle/audit event records |
| ResearchArtifact | research_artifacts | Versioned research/candidate lifecycle artifacts |
| EvaluationRun | evaluation_runs | Reproducible walk-forward evaluation run |
| FrozenPrediction | frozen_predictions | Immutable prediction output frozen before outcome reveal |
| CycleCheckpointRecord | cycle_checkpoints | Persisted FSM state/version/event |
| DurableJob | durable_jobs | PostgreSQL-backed durable job queue records |
| AuditEvent | audit_events | Append-only audit lifecycle events |
| SupervisorRecord | supervisor_records | Immutable supervisor snapshots/reviews/findings/approvals |

## 3. Important field groups and invariants

### 3.1 Instrument and market history

Instrument has a unique internal symbol, optional broker symbol, asset class/currencies, contract specification and effective-time metadata.

InstrumentContractRevision records instrument/revision identity, broker symbol, currencies, contract specification, canonical hash, observed/recorded UTC times and source. Repeated identical observations should not create meaningless new revisions; changed contract data must be chronologically valid.

MarketRecord stores record identity/revision, kind, instrument/timeframe, event_time_utc and available_at_utc, quote or OHLC/volume fields, source, quality flags and source metadata. A point-in-time query must filter by availability time, not merely event time.

### 3.2 News

NewsSource records source identity/provider and terms/reliability metadata. NewsArticleRevision stores stable article key/revision, source, published_at_utc, ingested_at_utc, optional corrected_at_utc, language, URL, content hash, status and content reference. Publication time and ingestion time are separate; late-arriving articles cannot be backdated into earlier decisions.

NewsAssessment is tied to an article revision and model version, stores structured assessment JSON and creation time, and is immutable at the database layer in the current migration chain.

### 3.3 Snapshots, features and forecasts

DatasetSnapshot stores unique snapshot identity/hash, as-of time, query specification and member manifest. FeatureSet references its source snapshot and records instrument/timeframe/as-of/feature version/value payload. Forecast records issued/target time, model version, forecast payload and optional snapshot/feature provenance.

Snapshot verification must recompute canonical content identity. Do not update a snapshot or feature row in place to represent new inputs; create a new immutable identity.

### 3.4 Decision, risk and execution

TradeProposalRecord stores correlation ID, proposal hash, instrument, decision and payload. RiskDecisionRecord stores proposal hash, approval flag, reason codes and payload. DailyRiskState stores account/server/trading date and equity/balance markers. RiskApprovalToken stores a hash (never raw token), proposal hash, account, instrument, side, volume, creation/expiry and consumption time. TradingEvent stores event kind, unique idempotency key, optional broker ticket, correlation ID, occurrence time and payload.

Approval must be single-use, time-bounded and bound to the exact proposal/order fields. Do not store raw approval tokens. Do not use database writes as a substitute for revalidating MT5 state immediately before submission.

### 3.5 Research, evaluation and supervision

ResearchArtifact stores version key, artifact hash, parent, status, payload and creation time. EvaluationRun stores run key, dataset snapshot, protocol version, seed, status and payload. FrozenPrediction ties immutable prediction hashes/payloads to an evaluation run and freeze time. SupervisorRecord stores record kind, decision snapshot hash, stage, content hash, creation time and payload.

Agent 09 cannot write active strategy aliases. Agent 10's future outcome access must remain separated from agent-facing as-of inputs. Supervisor records preserve review provenance and must not grant execution authority.

### 3.6 Orchestration and audit

CycleCheckpointRecord stores correlation ID, state, optimistic version, last event, update time and reason. DurableJob has job type, unique idempotency key, status, availability/lease, attempts and payload. AuditEvent stores actor, event type, optional correlation ID, occurrence time and payload.

Audit lifecycle is append-only. A caller-owned transaction may commit or roll back market/news work; independent audit records must accurately preserve the staged and final transaction outcome.

## 4. Repository and transaction boundaries

Observed repository APIs include:
- MarketRepository.append_revision(record)
- NewsRepository.append_revision(article)
- DurableJobRepository.enqueue(...), claim(lease=..., now_utc=...), complete(job_id), retry(job_id, available_at_utc)

PointInTimeDataService exposes market_records(...), news_articles(...) and add_market_record(...). SnapshotService exposes create(...), get_or_create(...) and verify(row). Verify current signatures before use; these names are navigation aids, not a complete API contract.

Use Unit of Work ownership explicitly. A service receiving a Session must respect whether the caller owns the transaction. Never commit or roll back a caller's transaction unless the service contract explicitly owns it.

## 5. Alembic migration history at baseline

The tree contains these migration files:
1. 0001_m2_persistence.py
2. 0002_m3_bar_fields.py
3. 0003_broker_time_metadata.py
4. 0004_quant_feature_immutability.py
5. 0005_risk_approval_tokens.py
6. 0006_daily_risk_state.py
7. 0007_forecast_provenance.py
8. 0008_instrument_contract_history.py
9. 0009_market_data_audit_append_only.py
10. 0010_news_assessment_immutable.py

Read each revision's down_revision and operations to establish the actual graph/head. The numeric filenames alone are not sufficient evidence of chain order.

## 6. Required migration workflow

1. Inspect ORM model and all code/query consumers.
2. Define backward-compatible forward migration and downgrade behavior where safe.
3. Never edit an already-applied migration.
4. Add indexes/constraints from measured query requirements, not speculation.
5. Test fresh database upgrade to head.
6. Test supported previous-head upgrade to head.
7. Test triggers/constraints and expected UPDATE/DELETE rejection.
8. Test rollback, duplicate/concurrency and idempotency behavior.
9. Verify point-in-time query semantics after migration.
10. Back up any persistent operator database before applying migrations.

## 7. PostgreSQL verification

The CI workflow includes a PostgreSQL migrations/integration job. At the baseline it passed on commit dd2f529af24c9a85f2f012bf21c759b9cfdce190 in run 52129209438, including schema/append-only guard verification.

CI does not prove backup/restore on the operator's database. Before release, restore a verified backup into an isolated PostgreSQL instance and run schema, row-count, snapshot-hash and application-readiness checks.

## 8. Data retention and privacy

The repository is public by operator decision. Do not place broker identifiers beyond non-secret configured identity, account numbers, credentials, personal information, private news content or local artifacts in tracked files. Runtime database data, logs, model files and exports belong outside the source tree and must be covered by documented backup/retention policy. Do not invent retention periods; obtain an explicit product decision and document it before implementation.


## 9. Durable queue and interval scheduler — Phase 01 verified behavior

`DurableJobRepository` validates job type, idempotency key, JSON-object payload, UTC availability and positive claim lease. Concurrent idempotency-key collisions resolve to the already persisted job when visible after savepoint rollback. Claims use PostgreSQL `FOR UPDATE SKIP LOCKED`, increment attempts, and can reclaim expired or orphaned running leases. Retry clears the lease and sets a new UTC availability time; completion clears the lease and sets the terminal complete state.

`InProcessScheduler` registers `IntervalSchedule` definitions and uses stable schedule/slot keys. Each tick materializes at most the latest due slot per registered schedule; missed intervals are coalesced rather than replayed in an unbounded burst. Repeated ticks and process restarts do not create duplicate queue rows for the same slot. The application host must register schedules and call `run_due()`; no background loop or job execution is implied.

PostgreSQL CI verifies that a second session cannot claim a row while the first session holds its row lock, and that the row becomes reclaimable after lease expiry. Before concurrent long-running workers are activated, completion/retry must be fenced by the current attempt/owner token and long-running jobs need lease heartbeat; lease expiry alone does not stop a still-running original process. See `tests/test_repositories.py`, `tests/test_scheduler.py`, `tests/test_postgres_migrations.py` and CI run 52453709172.
