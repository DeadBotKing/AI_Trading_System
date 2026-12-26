# M3 — MetaTrader 5 Read-only Integration & Data Bridge

## Security boundary

M3 is a read-only integration milestone. It may inspect the terminal, account identity, broker symbols and contract metadata, quotes, and historical bars. It must not place, modify, close, or cancel orders. The adapter deliberately has no `order_send`, `order_check`, or position/order mutation methods. Agent 7 execution remains out of scope until the separately gated M8 milestone.

The adapter imports the `MetaTrader5` Python package lazily. Unit and API tests use an injected fake terminal module and do not require a broker login. The real package and terminal must be installed on the target Windows 11 PC.

## Account identity

Before exposing any market data, the adapter requires:
- successful terminal initialization;
- terminal connected state;
- an account record;
- MT5 account mode positively equal to `ACCOUNT_TRADE_MODE_DEMO`;
- `trade_allowed` is captured in the account snapshot but is not required for read-only collection. A demo account with trading disabled can still provide market/history data; execution and risk approval require trading permission.
- exact match of configured demo login and server;
- `TRADING_MODE=demo`, `LIVE_TRADING_ENABLED=false`, and inactive kill switch.

Account identity is rechecked before each public read. A changed, unknown, real, contest, disconnected, or mismatched account fails closed. Configure the expected demo login and server locally; never commit them to Git.

## Read operations

- Enumerate broker symbols using `symbols_get`.
- Read the broker's actual symbol metadata using `symbol_info`: currencies, contract size, point/digits, tick size/value, volume limits/step, stops/freeze levels and trade mode.
- Read a current bid/ask quote and normalize its timestamp to UTC.
- Read historical bars by symbol, timeframe and explicit UTC range using `copy_rates_range`.
- Preserve OHLC anomalies as quality flags; do not silently repair broker data.
- Persist discovered instrument metadata and bars through the SQLAlchemy models. Bar writes are append-only and idempotent; changed or previously unclassified legacy bars receive a new immutable revision, while identical closed bars are counted as duplicates. New rows carry an explicit `bar_status=closed` provenance marker.
- Quote staleness and bar-gap candidates are explicit checks. Gap candidates are not automatically called missing market sessions; broker session calendars must be applied before classifying them.

## Local read-only API

The standard-library HTTP facade exposes only:
- `GET /v1/account`
- `GET /v1/symbols`
- `GET /v1/quote?symbol=EURUSD`
- `GET /v1/bars?symbol=EURUSD&timeframe=M5&from=2026-01-01T00:00:00Z&to=2026-01-02T00:00:00Z`

Every request requires `Authorization: Bearer <token>`. Tokens must contain at least 32 characters and are supplied in memory from local secret configuration. The server rejects non-loopback bind addresses; default is `127.0.0.1:8765`. It sets `Cache-Control: no-store`, suppresses request logging, and returns 405 for POST/PUT/PATCH/DELETE. Do not expose this port to LAN or the public internet.

## Target Windows validation (not performed by CI)

On the target Windows 11 workstation, after installing MT5 and signing in to the intended demo account:

1. Install the application and optional MT5 Python package in the project virtual environment.
2. Configure the expected demo login and exact broker server locally.
3. Run the read-only diagnostic; verify the terminal, account mode, login and server.
4. Confirm the three configured instruments are discovered by their actual broker names; record any suffix/prefix mapping.
5. Inspect contract size, tick size/value, digits, volume min/max/step and stop/freeze levels against MT5's symbol specification.
6. Read a quote and a small UTC historical range; compare timestamps and OHLC values with the MT5 terminal.
7. Disconnect the terminal, switch to a non-demo account, or alter the expected login/server; confirm every read fails closed.
8. Confirm the local API rejects missing/invalid tokens and refuses a non-loopback bind.
9. Confirm no order, position, or account state is changed by the bridge.

A successful mock CI test is not a real broker connection. Target validation remains **NOT VALIDATED ON TARGET WINDOWS** until the operator completes this checklist.
