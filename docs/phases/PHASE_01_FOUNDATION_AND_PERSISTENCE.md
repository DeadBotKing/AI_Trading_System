# Phase 01 — Core Foundation and Persistence

**Goal:** Deliver the typed, secure, auditable runtime and persistence foundation used by all agents.  
**Dependencies:** Phase 00 repository audit.  
**Status:** VERIFIED COMPLETE — source-level exit criteria passed.  
**Implementation baseline (code):** `29301abd4841a42564d669c95be70e5af55d794d`  
**CI evidence:** [Run 52453709172](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52453709172) — all four jobs succeeded.

## Work packages

### 01.1 Runtime and configuration
- [x] Verify supported Python 3.11–3.13 environment and reproducible dependency installation.
- [x] Validate typed settings, bounded PostgreSQL pool defaults, secret handling and startup diagnostics.
- [x] Verify loopback-only workspace/database/model endpoint restrictions, demo-only fail-closed defaults, structured logs, correlation IDs and API error boundaries.

**Implemented configuration contracts:** `LocalLLMSettings`, `DatabasePoolSettings`, `DashboardAuthSettings`, loopback-only `APP_HOST`, loopback PostgreSQL validation and bounded SQLAlchemy pool configuration. The example environment's `DATABASE_POOL_SIZE` and `DATABASE_MAX_OVERFLOW` values are parsed, validated and applied by both the operator API and command-line engine factory.

### 01.2 Domain contracts and workflow safety
- [x] Verify immutable/versioned Pydantic contracts and UTC/time-provenance validation.
- [x] Verify persisted workflow checkpoints, allowed FSM transitions, optimistic version checks and fail-closed demo safety gates.
- [x] Verify queue-level retry and lease-expiry timeout/reclaim behavior.

**Boundary:** End-to-end cancellation propagation across a running worker and a background worker-host lifecycle are orchestration-integration concerns, not claimed as complete by this phase. The queue claim lease is a recovery timeout, not a hard execution deadline.

### 01.3 PostgreSQL and migrations
- [x] Verify SQLAlchemy models, the linear Alembic chain and clean-database upgrade to head.
- [x] Verify repository and Unit-of-Work transaction ownership and rollback behavior.
- [x] Implement and test a PostgreSQL-backed durable queue plus a deterministic in-process interval scheduler without Redis.
- [x] Verify append-only audit/revision/snapshot behavior and PostgreSQL `FOR UPDATE SKIP LOCKED` worker claims.

**Scheduler contract:** `InProcessScheduler.run_due()` materializes due interval slots as durable jobs. Missed intervals are coalesced to the latest due slot; stable schedule/slot idempotency keys prevent duplicate rows on repeated ticks or process restarts. Schedule definitions must be registered by the host at startup. The scheduler does not execute jobs or start its own background thread.

### 01.4 Point-in-time data foundation
- [x] Verify as-of queries, availability timestamps, snapshot manifests and content hashes.
- [x] Verify historical consumers use point-in-time services rather than unrestricted latest-record reads.
- [x] Verify quality flags, duplicate handling, append-only revisions and deterministic replay boundaries.

## Exit criteria
**Passed for the source-level foundation:** clean dependency installation; all configured Windows quality jobs; PostgreSQL 17 migration/integration job; core safety, queue, checkpoint, append-only and point-in-time tests; updated schema and operations references.

## Verification evidence

| Check | Result |
|---|---|
| Windows Python 3.11 | 505 passed, 17 skipped; Ruff lint/format and strict mypy passed |
| Windows Python 3.12 | 505 passed, 17 skipped; Ruff lint/format and strict mypy passed |
| Windows Python 3.13 | 505 passed, 17 skipped; Ruff lint/format and strict mypy passed |
| PostgreSQL 17 | 17 integration tests passed; clean `alembic upgrade head` |
| Migration head | `0010_news_assessment_immutable` |
| GitHub Actions | 4/4 jobs succeeded — run 52453709172 |

The 17 Windows skips are PostgreSQL-only integration tests; those execute in the dedicated PostgreSQL job. The Windows pytest runs each emitted one non-blocking Starlette/httpx deprecation warning.

## Deferred and external evidence
- The scheduler is a queue producer, not a worker daemon. The host loop, worker supervision, cooperative cancellation and cross-agent dependency orchestration remain in later orchestration/integration phases. Before enabling concurrent long-running workers, add attempt/owner fencing to completion and retry plus lease heartbeat: the current lease permits stale-job reclamation but does not terminate the original worker or prove that a later completion still belongs to the current claim.
- The CI PostgreSQL instance is disposable. Backup/restore against the operator's actual Windows PostgreSQL installation is still an operations acceptance task.
- MT5 terminal commissioning, actual Unsloth model installation/quality, target-PC resource tests and all broker demo-account approvals remain separate target-environment gates.

## Safety gate
No broker order submission or live-account capability is authorized by Phase 01. v1 remains demo-only; the kill switch remains fail-closed by default.
