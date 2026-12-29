# Phase 02 — MT5 Read-Only Data Bridge

**Goal:** Reliably discover and ingest broker market data without any order capability.  
**Dependencies:** Phases 00–01.  
**Status:** SOURCE-LEVEL IMPLEMENTATION VERIFIED; TARGET-PC ACCEPTANCE BLOCKED pending operator-run Windows MT5 commissioning.  
**Code scope:** terminal lifecycle and diagnostics, exact demo identity, broker metadata/quotes/bars, UTC provenance, closed-bar history, PostgreSQL ingestion, export and authenticated loopback GET API.

## Work packages

### 02.1 Terminal and account identity

- [x] Implement lazy MT5 package loading and explicit/automatic terminal initialization.
- [x] Verify connection lifecycle: idempotent connect, account revalidation on reads, connected-state invalidation after read/guard failure, cleanup after initialization failure, retryable shutdown and explicit reconnect after close.
- [x] Require exact configured demo login/server and positively identified DEMO account; reject unknown, contest, real, disconnected or mismatched identity.
- [x] Keep `LIVE_TRADING_ENABLED=false`; allow read-only collection when the execution kill switch is active.
- [x] Capture non-secret terminal executable/data paths, name/company, build, terminal version, Python package version, max-bars setting and broker timezone in `terminal_snapshot()` and doctor output.
- [!] Verify the actual installed terminal path, build, package version, login and server on the operator's Windows 11 workstation.

### 02.2 Broker metadata and market data

- [x] Discover actual symbol names and retrieve broker contract metadata: currencies, contract size, point/digits, tick size/value, volume min/max/step, stop/freeze levels and trade mode.
- [x] Validate positive Bid/Ask, `ask >= bid`, UTC event time, separate receive/availability time and source epoch provenance.
- [x] Normalize MT5 Unix epochs directly to UTC; derive broker-local display time from the configured IANA zone without shifting the epoch.
- [x] Request date-range bars with UTC-aware datetimes; normalize and sort OHLC data; reject duplicate/future timestamps and preserve quality flags for malformed OHLC/volume/spread.
- [x] Exclude the current forming candle from both range reads and maximum-history reads. Maximum-history retrieval starts at MT5 bar index 1 and retains a close-time guard.
- [x] Add an idempotent, dry-run-first append-only repair for historical bars and quote ticks stored under the former broker-wall-time epoch interpretation; corrected rows retain original source epoch and link to superseded keys.
- [x] Exclude superseded logical keys from point-in-time reads, dashboard market-data queries, latest-quote reads and CSV exports.
- [x] Validate stale quotes, duplicates, gap candidates, malformed data, out-of-order batches and append-only correction/revision handling.
- [~] Trading-session windows are not claimed: the official Python API does not document a stable weekday-session enumeration method. Do not infer sessions from `symbol_info.session_open/session_close` price fields; use an operator-approved external calendar before session-aware gap classification.
- [!] Confirm actual Alpari symbol contract fields and broker-local display timezone against the live demo terminal.

### 02.3 History ingestion and read API

- [x] Discover bounded maximum history and report requested limit, terminal `maxbars`, returned count, oldest/newest timestamps and limit status.
- [x] Fetch all requested symbol/timeframe pairs before persistence in Agent 01; validate batch envelopes before any write.
- [x] Persist bounded, idempotent PostgreSQL bar revisions and instrument contract revisions; preserve tick volume, spread, real volume, source epochs, broker-local timestamps and quality flags.
- [x] Keep broker/network calls outside caller-owned DB transactions; persist the multi-pair write phase in one savepoint and verify rollback behavior.
- [x] Persist collection lifecycle audit events independently of the caller transaction, including committed/rolled-back outcomes.
- [x] Export stored bars atomically to CSV, streaming rows and preserving timestamps, volume, spread, revisions and quality/provenance metadata.
- [x] Provide bearer-authenticated loopback-only GET routes for account identity/metrics, terminal diagnostics, symbols, contract metadata, quote, history coverage and closed bars.
- [x] Reject non-loopback binding, weak tokens and write methods; no order endpoint or order method exists in the read-only adapter.

### 02.4 Target-PC acceptance

- [!] Run read-only doctor against the actual Windows MT5 terminal and retain sanitized output.
- [!] If the database contains pre-fix MT5 history, take a backup, inspect repair dry-run candidates and explicitly apply the append-only timestamp repair before downstream Agent 02/05/06 use.
- [!] Record the three configured instruments' exact broker symbols and contract metadata.
- [!] Sync configured history and inspect actual coverage, gaps, session-calendar caveats and terminal/request limits.
- [!] Exercise terminal restart/reconnect, unavailable symbol, account switch, network/broker outage and shutdown recovery.
- [!] Compare UTC epochs, broker-local display times, quotes and OHLC bars against the terminal UI and official API contract.
- [!] Confirm the target API is loopback-only and no broker order/position/account state is modified.

## Verification evidence

- Verified code baseline: `fc76faea8b967058559e853021495a69f3b748dc`; [GitHub Actions run 52460492119](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52460492119) passed all four jobs.
- Windows Python 3.11, 3.12 and 3.13: **509 passed, 17 skipped** on each; Ruff lint/format and strict mypy passed.
- PostgreSQL 17: **17 integration tests passed** and clean `alembic upgrade head`.
- Source and tests: `app/adapters/mt5/client.py`, `app/adapters/mt5/read_api.py`, `app/services/broker_time.py`, `app/services/mt5_data_bridge.py`, `app/services/mt5_timestamp_repair.py`, `app/data/point_in_time.py`, `app/dashboard/queries.py`, `app/agents/agent_01_market_data/collector.py`, `scripts/mt5_common.py`, `scripts/mt5_readonly_doctor.py`, `scripts/mt5_history_sync.py`, `scripts/mt5_history_export.py`, `scripts/mt5_reconcile_legacy_utc_timestamps.py`, `scripts/run_forecast_cycle.py`, `tests/test_mt5_read_only.py`, `tests/test_mt5_read_api.py`, `tests/test_mt5_timestamp_repair.py`, `tests/test_mt5_execution.py`.
- PostgreSQL append-only contract revisions and market-data/audit protections are covered by the dedicated PostgreSQL migration/integration job.
- CI uses injected fake MT5 modules. It cannot prove a real broker connection, target terminal behavior, actual broker symbols/contracts, broker session schedules or history coverage.
- Official UTC semantics: [copy_rates_range](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py), [copy_rates_from_pos](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py).

## Exit criteria

**Source-level exit:** code contracts, focused tests, PostgreSQL integration, API safety, legacy bar/tick repair and documentation must all pass CI on the final code baseline. Target-PC acceptance remains separate.  
**Full phase exit:** source-level exit plus every 02.4 target-PC item and operator review. Until target evidence is recorded, Phase 02 remains **BLOCKED/PARTIAL**, not complete.

## Safety gate

This phase remains strictly read-only. Do not add `order_send`, order modification, order close/cancel or any order endpoint to Agent 01 or the read API. The separate execution adapter remains behind its independent operator authorization gate.
