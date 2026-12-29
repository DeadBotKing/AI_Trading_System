# Operations Runbook — AI Trading System

**Repository:** DeadBotKing/AI_Trading_System  
**Inspection baseline:** 29301abd4841a42564d669c95be70e5af55d794d  
**Target:** Windows 11, Python 3.11–3.13, PostgreSQL 17, MT5 demo terminal  
**Status:** Source-verified operator procedures for existing commands; installer/updater and full unattended operations are not yet implemented.

> This runbook documents commands that exist in the inspected repository. It does not imply that the full product is production-ready. Never enable live trading. Agent 07 order execution is not authorized by this runbook.

## 1. Before you start

Required:
- Windows 11 x64.
- Python 3.11, 3.12 or 3.13.
- Git.
- PostgreSQL 17 reachable locally.
- MT5 terminal installed and manually logged in to the intended demo account for MT5 procedures.
- Unsloth Desktop/Studio local OpenAI-compatible endpoint only for LLM-dependent workflows.
- A clean clone of the canonical `main` branch.

Do not place broker passwords, database passwords, API keys, dashboard passwords or session secrets in Git. Do not copy a production database into a disposable test environment.

## 2. Clone and install

~~~powershell
git clone https://github.com/DeadBotKing/AI_Trading_System.git
Set-Location AI_Trading_System
git switch main
git pull --ff-only origin main

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,workspace]"
~~~

Python 3.11–3.13 are the supported CI matrix. Use the same interpreter for installing and running commands. MT5 integration is Windows-only; install the optional package in this venv when needed:

~~~powershell
python -m pip install -e ".[mt5]"
~~~

Do not install MetaTrader5 globally or into a different Python environment.

## 3. Configure local environment

1. Copy `.env.example` to `.env`.
2. Read `app/core/settings.py`, `scripts/mt5_common.py`, dashboard auth settings and `.env.example` before setting values.
3. Set `DATABASE_URL` to the local PostgreSQL database.
4. For local LLM calls, configure `LOCAL_LLM_BASE_URL` and `LOCAL_LLM_MODEL`; optional `LOCAL_LLM_API_KEY`, `LOCAL_LLM_TIMEOUT_SECONDS` and `LOCAL_LLM_MAX_RESPONSE_BYTES` follow `app/core/settings.py`.
5. `DATABASE_POOL_SIZE` (default 5, allowed 1–50) and `DATABASE_MAX_OVERFLOW` (default 5, allowed 0–100) are validated and applied by `app/data/db.py`.
6. For MT5 read-only operations, set the expected demo login/server, optional terminal path and `MT5_BROKER_TIMEZONE` (IANA zone used only for broker-local display). MT5 Python epoch values are UTC and must not be shifted by this setting. The broker password stays inside the MT5 terminal; do not put it in `.env`.
7. For the operator workspace, set `DASHBOARD_USERNAME`, a generated `DASHBOARD_PASSWORD_HASH`, and a random `DASHBOARD_SESSION_SECRET`. Keep `APP_HOST=127.0.0.1`.
8. Keep `TRADING_MODE=demo` and `LIVE_TRADING_ENABLED=false`. Do not create a configuration that enables live execution.

To create the dashboard password verifier, use the existing interactive script:

~~~powershell
python -m scripts.create_dashboard_password_hash
~~~

Generate a session secret locally:

~~~powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
~~~

Store both values only in local `.env`. Never paste secrets into tickets, logs or this repository.

## 4. Database initialization and safe migration

Before applying migrations to an existing operator database, take and verify a PostgreSQL backup. Use an isolated disposable database for developer tests.

~~~powershell
alembic upgrade head
alembic current
alembic heads
~~~

Review `migrations/versions/` and `docs/DATABASE_SCHEMA_REFERENCE.md` before any schema change. Never edit an applied migration; create a forward migration and test both fresh install and upgrade from the supported previous head.

The CI workflow creates a disposable PostgreSQL 17 service, applies `alembic upgrade head`, and runs `tests/test_postgres_migrations.py`. That does not replace backup/restore acceptance on the operator's actual database.

## 5. Run quality gates

~~~powershell
python -m pytest
ruff check .
ruff format --check .
mypy
node --check app/dashboard/static/app.js
~~~

The CI workflow currently runs:
- Windows Python 3.11, 3.12 and 3.13: unit tests, dashboard JavaScript syntax, configured Ruff lint/format scopes and strict mypy scopes.
- PostgreSQL 17: migrations to head and PostgreSQL migration/append-only integration tests.

The Ruff and mypy CI commands use explicit path scopes. A developer should still run the project-wide commands above and fix newly exposed issues only when the project configuration supports those scopes; do not silently broaden or weaken CI to hide failures.

## 6. MT5 read-only commissioning

### 6.1 Terminal preparation

1. Install/open MetaTrader 5.
2. Log in manually to the intended demo account.
3. Confirm broker server and account identity in the terminal.
4. Set the terminal's maximum chart history as high as supported.
5. Configure expected demo login/server and optional terminal path locally.
6. Ensure the application remains in demo mode with live trading disabled.

### 6.2 Verify terminal and account

~~~powershell
python -m scripts.mt5_readonly_doctor
~~~

Expected successful output includes `status=connected`, `demo_identity_verified=true`, terminal executable/data paths, terminal build, package version, configured broker timezone, discovered broker symbols and `order_methods_available=false`.

Probe history coverage for an actual discovered symbol:

~~~powershell
python -m scripts.mt5_readonly_doctor --symbol EURUSD_i --timeframe H1 --max-bars 2000000
~~~

Use the exact broker symbol returned by the terminal; suffixes are broker-specific. The doctor supports `--symbol`, `--timeframe` and `--max-bars`. It does not place orders.

### 6.3 Synchronize history

After PostgreSQL is configured and migrations are applied:

~~~powershell
python -m scripts.mt5_history_sync --symbols EURUSD_i,XAUUSD_i --timeframes M5,M15,H1 --max-bars 2000000
~~~

The actual CLI accepts comma-separated `--symbols`, `--timeframes` and integer `--max-bars`. Defaults are read from environment settings. The command records latest quotes, collects bars through the read-only collector and reports per-pair successes/failures. A nonzero exit means at least one pair failed; inspect each failure before rerunning.

Do not assume the broker exposes every requested timeframe or the requested number of bars. Record actual oldest/newest timestamps and limits reached. Never silently fill gaps from another provider.

### 6.4 Review and repair history imported before the UTC correction

The repair tool covers both historical bars (`source_time_epoch`) and quote ticks (`source_time_epoch_ms`). It is dry-run by default:

~~~powershell
python -m scripts.mt5_reconcile_legacy_utc_timestamps
~~~

Review every sample and candidate count. The tool only selects rows whose stored event timestamp exactly matches the former broker-wall-time conversion. Take a PostgreSQL backup before applying. If the samples are expected, explicitly append corrected UTC records and supersession revisions:

~~~powershell
python -m scripts.mt5_reconcile_legacy_utc_timestamps --apply
~~~

The operation is append-only and idempotent. It never updates/deletes old records. Point-in-time, dashboard, latest-quote and CSV consumers exclude superseded logical keys. Re-run the command after applying; it should report already-superseded/already-correct rows and no new writes. Rows with missing provenance, DST/legacy-policy mismatch or corrected-key payload conflicts are skipped for manual review. Do not run Agent 02/05/06 on pre-fix MT5 data until this review is complete.

## 7. News collection and analysis

The source registry is `config/news_sources.toml`. Each source must be reviewed for current terms, automation permission, rate limits and host policy before production use.

Collect configured feeds once:

~~~powershell
python -m scripts.news_collect --retry-attempts 2 --retry-backoff-seconds 1
~~~

Optional flags verified in source: `--config`, `--retry-attempts` (0..5), `--retry-backoff-seconds` (0..30). The command is a one-shot worker; schedule it with Windows Task Scheduler only after source approvals. Configure the task not to overlap an existing run.

Run local news analysis:

~~~powershell
python -m scripts.news_intelligence_analyze
python -m scripts.news_intelligence_analyze --as-of 2026-12-27T12:00:00Z
python -m scripts.news_intelligence_analyze --article-keys "source:key1,source:key2"
~~~

The `--as-of` value must be an explicit UTC-aware ISO-8601 timestamp. The local model endpoint must be configured and available. There is no cloud fallback. Model output is schema-validated and persisted as immutable assessments.

## 8. Quantitative report and forecast/decision cycle

The quantitative report entry point is `scripts/quant_analysis_report.py`; inspect its `--help` before running because supported CLI arguments may evolve.

The current integrated forecast/decision command is:

~~~powershell
python -m scripts.run_forecast_cycle --instrument EURUSD_i --horizon-minutes 60
~~~

The source requires the instrument to be present in `ENABLED_INSTRUMENTS`, demo mode with live trading disabled, a positive horizon in minutes that is a multiple of 60 (maximum 5000), PostgreSQL and a working local model provider. The cycle uses read-only MT5 quote access, Agent 02, Agent 05 and Agent 06, persists forecasts/proposal, and explicitly does not submit broker orders. Confirm actual CLI and current configuration before use.

## 9. Start the local operator workspace

~~~powershell
python -m scripts.run_operator_workspace
~~~

The script loads local `.env`, validates that `APP_HOST` is a loopback IP and that `APP_PORT` is within 1..65535, then starts the FastAPI/Uvicorn application factory. Default address is `http://127.0.0.1:8000`.

Dashboard auth requires configured credentials and session secret. Keep the workspace loopback-only. Do not expose it through router port forwarding, public reverse proxies or LAN binding in v1.

The optional MT5 read API is a separate process:

~~~powershell
python -m scripts.mt5_read_api
~~~

It requires `MT5_READ_API_TOKEN` of at least 32 characters and supports authenticated GET requests only. Its host must remain loopback. It is not the dashboard and it does not expose order methods.

## 10. Stop, restart and recovery

- Stop foreground CLI/workspace processes with their normal interrupt/termination path.
- Do not kill PostgreSQL while a migration or write transaction is running.
- After unexpected shutdown, inspect logs and database state before restarting scheduled workers.
- Before any future execution feature is authorized, reconcile MT5 orders/deals/positions before retrying an uncertain submission. Never blindly retry an order timeout.
- After restoring a database, verify Alembic head, row counts, foreign-key integrity, snapshot hashes, audit history and app readiness in an isolated test before reconnecting MT5.
- Execution must remain disabled after an unexpected shutdown until an explicit health/authorization check exists and passes.

**Not implemented at this baseline:** a complete `install.ps1`, `doctor.ps1`, `start.ps1`, `stop.ps1`, `test.ps1` installer/service manager, signed incremental updater, automated rollback engine, scheduled backup manager and fully validated restore wizard. These are product requirements in `WINDOWS_DEPLOYMENT.md`, not existing scripts. Do not tell the operator these capabilities are available.

## 11. Incident handling

| Symptom | Immediate safe action | Evidence to collect |
|---|---|---|
| MT5 identity unknown/mismatch | Stop MT5-dependent workflows; do not continue on a different account | Doctor output with identifiers redacted, terminal server/mode, logs |
| PostgreSQL unavailable | Stop persistence-dependent workers; do not bypass the DB | Service status, sanitized connection error, migration head |
| Local LLM unavailable/invalid output | Mark analysis unavailable; downstream strategy should abstain where required | Runtime/model identifier, health response, sanitized error and timestamp |
| Stale or malformed market/news data | Do not create a directional decision from it | Snapshot ID, as-of cutoff, quality flags and source timestamps |
| Unknown execution outcome | Do not resubmit; execution is not authorized by this runbook | Broker order/deal/position reconciliation, idempotency key and audit events |
| Suspected secret exposure | Revoke/rotate affected secret and remove exposure through approved incident procedure | Secret type, locations, time window; never copy the secret into the incident record |

## 12. Release and change procedure

Follow `docs/DEVELOPER_BUILD_MANUAL.md` §8 and `docs/TEST_AND_ACCEPTANCE_MATRIX.md`. A release candidate requires:
- current main commit and clean review;
- tests and CI green at that commit;
- migration/restore evidence where applicable;
- target Windows validation for MT5/local LLM/dashboard/update paths;
- checklist and known-issues records reconciled;
- explicit operator authorization for any gated execution milestone.

CI success alone is not target-machine acceptance.
