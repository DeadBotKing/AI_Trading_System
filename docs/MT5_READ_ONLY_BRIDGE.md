# M3 — MetaTrader 5 Read-only Integration & Data Bridge

## Security boundary

M3 is a strictly read-only integration milestone. It may inspect the terminal, account identity and metrics, broker symbols and contract metadata, quotes, positions/orders as read-only snapshots, and historical bars. It must not place, modify, close or cancel orders. `Mt5ReadOnlyClient` deliberately exposes no `order_send`, `order_check` or position/order mutation methods. Agent 07 execution remains out of scope until the separately gated execution milestone.

The vendor package is imported lazily. Unit and API tests inject a fake terminal module and do not require a broker login. The real package and terminal must be installed on the target Windows 11 PC.

## Account identity and kill switch

Before exposing any market data, the adapter requires:
- successful terminal initialization and connected state;
- an account record;
- account mode positively equal to `ACCOUNT_TRADE_MODE_DEMO`;
- exact match of configured demo login and server;
- `TRADING_MODE=demo` and `LIVE_TRADING_ENABLED=false`.

`trade_allowed` is captured in account diagnostics but is not required for read-only collection. The kill switch blocks execution, not observation: read-only market-data collection remains available while the execution kill switch is active. The separate execution adapter must enforce the full execution guard.

Account identity is rechecked before each public read. A changed, unknown, real, contest, disconnected or mismatched account fails closed. Configure the expected demo login and server locally; never commit them to Git.

## Terminal diagnostics

`terminal_snapshot()` records non-secret commissioning metadata:
- actual terminal executable path and data path;
- terminal name/company and build;
- terminal version tuple and installed Python package version, where available;
- terminal `maxbars` setting;
- configured broker IANA timezone.

The `mt5_readonly_doctor` emits these fields alongside the verified demo identity and discovered symbols. Do not include passwords, account passwords or secret tokens in evidence reports.

## Read operations

- Enumerate actual broker symbols using `symbols_get`; do not assume suffixes.
- Read broker contract fields using `symbol_info`: currencies, contract size, point/digits, tick size/value, volume limits/step, stops/freeze levels and trade mode.
- Read the latest bid/ask tick. `MarketQuote` enforces positive prices and `ask >= bid`; its event timestamp is UTC and receive time is stored separately as availability time.
- Read historical bars by symbol, timeframe and explicit UTC range using `copy_rates_range`.
- Read maximum currently exposed history using `copy_rates_from_pos` from bar index 1 (the latest completed candle), bounded by the request and terminal `Max. bars in chart`. Coverage reports requested/terminal limits and oldest/newest UTC timestamps.
- Preserve OHLC anomalies as quality flags; do not silently repair broker data.
- Persist discovered instrument metadata and bars through SQLAlchemy. Bar writes are append-only and idempotent; changed or previously unclassified legacy bars receive a new immutable revision, while identical closed bars are counted as duplicates. New rows carry `bar_status=closed` provenance.
- Quote staleness and bar-gap candidates are explicit checks. Gap candidates are not automatically called missing market sessions.

### Trading-session schedule limitation

The official MetaTrader5 Python API reference documents `symbol_info()` contract fields but does not document a stable Python binding for enumerating per-weekday trading-session windows. Do not mistake `session_open`/`session_close` price fields for session times or infer a calendar from observed bars. Until a broker-approved session calendar or verified supported API is supplied, gap detection remains candidate-only and session-aware completeness is not claimed.

## Local read-only API

The standard-library HTTP facade exposes authenticated GET routes only:
- `GET /v1/account`
- `GET /v1/account/metrics`
- `GET /v1/terminal`
- `GET /v1/symbols`
- `GET /v1/symbol/metadata?symbol=EURUSD`
- `GET /v1/quote?symbol=EURUSD`
- `GET /v1/history/coverage?symbol=EURUSD&timeframe=M5&max_bars=2000000`
- `GET /v1/bars?symbol=EURUSD&timeframe=M5&from=2026-01-01T00:00:00Z&to=2026-01-02T00:00:00Z`

Every request requires `Authorization: Bearer <token>`. Tokens must contain at least 32 characters and are supplied in memory from local secret configuration. The server rejects non-loopback bind addresses; default is `127.0.0.1:8765`. It sets `Cache-Control: no-store`, suppresses request logging, and returns 405 for POST/PUT/PATCH/DELETE. Do not expose this port to LAN or the public internet.

## Legacy database timestamp repair

If MT5 bars or quote ticks were ingested before the UTC epoch correction, run `python -m scripts.mt5_reconcile_legacy_utc_timestamps` first. It is dry-run by default. Back up PostgreSQL, inspect candidate samples, then explicitly pass `--apply` to append corrected rows and supersession revisions. The script never updates/deletes old rows; point-in-time, dashboard, latest-quote and CSV consumers exclude superseded keys. Rows not exactly matching the former conversion are skipped for manual review.

## Target Windows validation (not performed by CI)

On the target Windows 11 workstation, after installing MT5 and signing in to the intended demo account:

1. Install the application and optional MT5 Python package in the project virtual environment.
2. Configure the expected demo login, exact broker server, optional terminal executable path and `MT5_BROKER_TIMEZONE` locally.
3. Run `python -m scripts.mt5_readonly_doctor`; verify terminal executable/data paths, terminal build/package version, account mode, login and server.
4. Confirm the three configured instruments are discovered by their actual broker names; record suffix/prefix mapping.
5. Inspect contract size, tick size/value, digits, volume min/max/step and stop/freeze levels against MT5's symbol specification.
6. Confirm the terminal's displayed broker-local time and UTC epoch/timestamps agree with the official Python API UTC contract; do not apply a second timezone offset.
7. Read a quote and a small UTC historical range; compare timestamps and OHLC values with the MT5 terminal.
8. Disconnect the terminal, restart it, switch to a non-demo account or alter expected login/server; confirm reads fail closed and reconnect only after re-verification.
9. Confirm the local API rejects missing/invalid tokens and refuses a non-loopback bind.
10. Confirm no order, position or account state is changed by the bridge.

A successful mock CI test is not a real broker connection. Target validation remains **NOT VALIDATED ON TARGET WINDOWS** until the operator completes this checklist.
