# Phase 02 — MT5 Read-Only Data Bridge

**Goal:** Reliably discover and ingest broker market data without any order capability.  
**Dependencies:** Phases 00–01.  
**Initial status:** PARTIAL — mocked CI coverage exists; target-terminal commissioning remains external.

## Work packages

### 02.1 Terminal and account identity
- [ ] Verify terminal discovery, initialization, shutdown, reconnect and restart behavior.
- [ ] Positively identify the configured demo account and broker server.
- [ ] Reject unknown, ambiguous or live account state.
- [ ] Record target terminal/build, Python package version and broker identity evidence without secrets.

### 02.2 Broker metadata and market data
- [ ] Discover actual symbol names, suffixes, contract specifications and trading sessions.
- [ ] Validate Bid/Ask, ticks, closed OHLC bars, spread and available volume fields.
- [ ] Preserve broker time, receive time, UTC conversion and DST ambiguity handling.
- [ ] Validate stale, duplicate, malformed, out-of-order and forming-candle behavior.

### 02.3 History ingestion and read API
- [ ] Verify maximum available history discovery and terminal/request limits per symbol/timeframe.
- [ ] Verify bounded/idempotent PostgreSQL ingestion, transaction rollback and coverage reporting.
- [ ] Verify authenticated loopback-only GET API and absence of order endpoints.
- [ ] Verify export/replay preserves timestamps, volume, spread and quality flags.

### 02.4 Target-PC acceptance
- [ ] Run read-only doctor against the actual Windows MT5 terminal.
- [ ] Record discovered broker symbols and contract metadata.
- [ ] Sync configured history and inspect coverage/gaps/limits.
- [ ] Exercise reconnect, terminal restart, unavailable symbol and broker/network failure.

## Exit criteria
Mocked tests and PostgreSQL integration pass; actual target terminal is verified as demo; history coverage is measured and reported; read-only boundary is confirmed by source/API tests and operator inspection.

## Safety gate
This phase must remain strictly read-only. Do not add order_send, order modification or order-close behavior to Agent 01 or the read API.
