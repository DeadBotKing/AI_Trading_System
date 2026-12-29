# Known Issues, Decisions and Handoff Blockers

**Inspection baseline:** 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5  
**Last reviewed:** 2026-12-29 (Phase 00 audit)  
**Purpose:** give the incoming developer an explicit list of known gaps. This is not a bug-free or release-ready declaration.

## 1. Binding decisions — do not reopen without operator approval

| ID | Decision | Developer consequence |
|---|---|---|
| D-01 | Develop only on `main`; no new development branches | Refresh main before each change; preserve archival branches |
| D-02 | v1 is demo-only; live trading prohibited | Fail closed on unknown/live account; never add a live override |
| D-03 | MT5 data collection is read-only | Agent 01 and read API cannot submit/modify orders |
| D-04 | Agent 08 is deterministic risk authority; Agent 07 is sole order submitter | Preserve exact-payload, expiring, single-use approval and execution boundary |
| D-05 | Local LLM inference uses Unsloth Desktop/Studio OpenAI-compatible API | No Ollama dependency; no cloud fallback in decision path |
| D-06 | CPU-first, GPU optional | Benchmark on target hardware; do not assume CUDA/VRAM support |
| D-07 | PostgreSQL is mandatory; Redis is not a v1 dependency | Use PostgreSQL durable queue and in-process scheduler |
| D-08 | Master Supervisor is advisory only | No order, risk-token, active-config or candidate-promotion authority |
| D-09 | Agent 09 proposes; Agent 10 evaluates; operator approves promotion | No self-modification or unattended strategy deployment |
| D-10 | Backtests must be chronological and point-in-time | Freeze predictions before outcome reveal; final holdout stays sealed |
| D-11 | Use broker-discovered symbol names/contract metadata | Never assume suffix-free symbols or hard-code contract values |
| D-12 | Local dashboard/API loopback-only by default | No LAN/public binding in v1 |

See MASTER_SPECIFICATION.md, IMPLEMENTATION_PLAN.md and the focused specifications for the full decision records.

## 2. Current handoff blockers

### B-01 — Checklist is behind the inspected repository head
The checklist header still identifies commit `62a7882...` as its last reconciliation, while the inspected main head is `03d2a91...`. Reconcile every open/partial/blocked item against current source, tests and target evidence before release.

### B-02 — Agent implementation reference is a navigation aid, not exhaustive generated API docs
`AGENT_IMPLEMENTATION_REFERENCE.md` lists inspected public entry points but deliberately omits many private helpers and exact field catalogs. Before changing an interface, inspect source and call sites. Extend the reference for any changed public contract.

### B-03 — API and database references need ongoing synchronization
`API_AND_EVENT_CONTRACTS.md` and `DATABASE_SCHEMA_REFERENCE.md` are source-derived snapshots. The database document is not a generated ERD and does not enumerate every exact SQL type/constraint/index. Re-fetch ORM, migrations, route registration and tests after changes.

### B-04 — Real MT5 commissioning remains external
CI uses mocked MT5. The operator's Windows terminal, actual demo login/server, broker symbols, history coverage, reconnect/restart and broker contract metadata still require target-PC validation. Keep the data adapter read-only.

### B-05 — News-source approval remains external
Agent 03 implements bounded RSS/Atom collection, but each enabled feed requires operator review of current provider terms, automation permission, rate limits and source trust. Do not add sources or scrape restricted sites without approval.

### B-06 — Local model runtime and semantic quality remain unverified
The code supports an OpenAI-compatible local provider. Actual Unsloth installation, model identity/version, resource profile, latency, Persian/English quality, JSON/evidence validity, instrument alias mapping and calibration need target-hardware testing. No cloud fallback.

### B-07 — Forecasting/decision acceptance requires independent evaluation
Agent 05/06 modules and tests exist. Their product-level quality, forecast calibration, out-of-sample benefit, abstention thresholds and strategy robustness must be established through Agent 10 protocol and the checklist. Do not equate unit tests with profitable or reliable signals.

### B-08 — Risk/execution gates are not cleared by code presence
Agent 08/07 code and tests exist, but target demo acceptance and explicit operator milestone approval are separate. No order submission until the relevant gate is formally cleared. Live trading remains prohibited.

### B-09 — Installer, updater and recovery automation are not complete
`WINDOWS_DEPLOYMENT.md` specifies setup/doctor/start/stop/test scripts, incremental updates, package integrity, safe maintenance mode and rollback. The inspected `scripts/` directory does not contain the full installer/service-manager/updater set. Treat these as outstanding product work.

### B-10 — Backup/restore is not target-verified
Database backup/restore and preservation of models, config, audit/supervisor records and artifacts require an actual isolated restore exercise. Do not claim recoverability solely from a documented procedure.

### B-11 — Checklist and README may describe milestone status more conservatively than code inventory
README identifies M4 as in progress; the repository contains additional Agent 05–10 and Supervisor source/tests. Reconcile status item by item. Do not infer complete milestones from code presence or change the README to claim full delivery without evidence.

### B-12 — Windows deployment specification has historical command drift
Revalidate every command against current `--help` and source. In particular, do not assume an old example's symbol names, environment names, script path or flags match the current CLI.

## 3. Required first tasks for the incoming developer

1. Refresh `main`, read `DEVELOPER_HANDOFF.md`, then read `DEVELOPER_BUILD_MANUAL.md`.
2. Read `PROJECT_COMPLETION_CHECKLIST.md` and reconcile B-01.
3. Run clean-checkout installation, unit suite, Ruff, mypy and PostgreSQL migration/integration.
4. Produce a verified Windows environment report (Python, PostgreSQL, MT5, local model runtime).
5. Close the highest-priority target blockers with evidence, without enabling execution.
6. Update this register and the checklist in the same logical change.

## 4. Change log

- 2026-12-27: created from the inspected main tree and current product/technical specifications. Open blockers are deliberately preserved rather than represented as completed.


### B-13 — GitHub governance and stale references remain open
The repository is public; main is the default branch, but branch metadata reports protected=false. Seven non-main refs remain (three stale feature/docs refs and four archival refs); all compare as zero commits ahead of main. Draft PR #2 remains open and targets docs/master-supervisor-and-assisted-trading, with head feature/agent05-agent06-ichimoku; both refs are behind main. Do not merge it as-is. The available GitHub connection cannot delete refs or configure branch protection. Operator/admin action: decide whether to close PR #2/remove stale refs and enable required checks on main.

### B-14 — Public repository has no explicit license
GitHub metadata reports public visibility and no license; pyproject.toml describes the project as proprietary. Operator must add a license or an explicit no-license policy before external contribution/redistribution.

### B-15 — Master specification model-runtime row was stale
The master specification previously described Ollama as a candidate, conflicting with the later Unsloth Desktop/Studio decision. The current row is corrected. Historical Ollama recommendations in IMPLEMENTATION_PLAN.md are preserved as history and superseded by B.83.

### B-16 — Product components exist beyond their acceptance gates
Agents 05–10, Supervisor and dashboard source/tests exist, but their scope is not equivalent to target acceptance or authorization. In particular Agent 07 remains gated; local model quality, forecast out-of-sample quality, risk target acceptance, full dashboard scope, installer and backup/restore remain open.


### B-17 — Scheduler host and worker lifecycle boundary (Phase 01)

**Decision:** The v1 interval scheduler is an in-process queue producer backed by PostgreSQL. It coalesces missed intervals to the latest due slot and uses deterministic schedule/slot idempotency keys. It does not spawn a background thread or execute queued work. The host must register schedule definitions and invoke `run_due()`; worker supervision, cooperative cancellation, dependency graphs and dead-letter policy remain later orchestration/integration work. A claim lease enables stale-job reclamation but does not kill a stuck worker process.

**Evidence:** `app/orchestration/scheduler.py`, `app/data/repositories.py`, `tests/test_scheduler.py`, `tests/test_postgres_migrations.py`, CI run 52453709172.


### B-18 — Durable queue claim fencing before worker activation

**Risk:** PostgreSQL `SKIP LOCKED` prevents two workers from claiming the same row while the first claim transaction holds the row lock. After the claim transaction commits and its lease expires, a second worker may reclaim the job even if the original process is still alive. The current `complete(job_id)` and `retry(job_id, ...)` methods do not yet require a claim-attempt/owner token, and the queue has no lease-heartbeat method. A stale worker could therefore race a reclaimed attempt.

**Required before concurrent long-running worker activation:** add an attempt/owner fencing token checked atomically by completion and retry, lease heartbeat/renewal, and cooperative cancellation/worker supervision. Until then, the queue/scheduler are source-level infrastructure primitives only; do not use them to run concurrent external side effects.

**Evidence:** `app/data/repositories.py`, `app/orchestration/scheduler.py`, `tests/test_postgres_migrations.py`; tracked as a later worker-host/integration acceptance gate.


### B-19 — MT5 Python timestamps are UTC epochs; broker timezone is display-only

**Correction:** The official MetaTrader5 Python API specifies that returned bar/tick timestamps are UTC and that date arguments should be UTC-aware. The earlier adapter policy reinterpreted epoch components as broker wall time, which could shift every event timestamp by the broker UTC offset and reject otherwise valid epochs during DST transitions. The adapter now converts Unix epochs directly to UTC, passes UTC-aware range bounds to MT5, and derives broker-local display values from the resulting UTC instant. `MT5_BROKER_TIMEZONE` is an explicit IANA display/provenance setting, not a timestamp offset.

**Evidence:** `app/services/broker_time.py`, `app/adapters/mt5/client.py`, `tests/test_mt5_read_only.py`, `docs/MT5_TIME_POLICY.md`; official references: https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py and https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py.

### B-20 — MT5 Python session-window enumeration is not a verified capability

The official Python integration reference does not document a stable `symbol_info_session_trade`/weekday session-window API. Do not treat `symbol_info.session_open` or `session_close` price fields as time windows, and do not infer broker sessions from gaps in bars. Keep gap candidates advisory until a broker-approved session calendar or verified supported binding is available. Target terminal inspection must record this limitation explicitly.


### B-21 — Append-only correction of legacy MT5 bar and quote-tick timestamps

The UTC epoch correction affects newly collected data immediately, but historical bars and quote ticks already stored under the former broker-wall-time conversion would remain shifted. `reconcile_legacy_mt5_timestamps()` and `scripts/mt5_reconcile_legacy_utc_timestamps.py` identify only bar/tick records whose stored event time exactly matches the previous algorithm and whose source epoch/timezone provenance is present. The command defaults to dry-run. With explicit `--apply`, it appends canonical UTC bar/tick records and supersession revisions; it never updates or deletes prior rows. Point-in-time, dashboard, latest-quote and CSV reads exclude every logical key carrying a supersession marker. Conflicts, ambiguous/missing provenance and unknown timestamp transformations are skipped for manual review.

**Operational gate:** take a PostgreSQL backup, review dry-run candidates, apply only when samples match the old policy, then verify idempotency and corrected data before running Agent 02/05/06.
