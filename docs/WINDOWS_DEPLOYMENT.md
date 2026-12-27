# Windows 11 Deployment Guide

## 1. Target

Single Windows 11 workstation. Exact CPU/GPU/VRAM/storage are not yet known; installer diagnostics must detect hardware and avoid assuming GPU acceleration.

## 2. Runtime strategy

Use a reproducible Python environment with pinned dependencies. Prefer Windows-native Python/MT5 integration. PostgreSQL may run natively or through a documented compatible Windows deployment. Redis is not required in v1. Do not assume Docker is installed.

MT5 terminal must be installed and configured by the operator with a demo account. The application must never ask the user to place broker credentials in source files.

## 3. Setup wizard

The setup script should:
1. Check Windows version/architecture.
2. Detect CPU, RAM, GPU/VRAM and free disk.
3. Check Python version and create a virtual environment.
4. Check MT5 terminal installation and Python package compatibility.
5. Check PostgreSQL availability and offer documented installation options. TimescaleDB is optional and must not be required for initial setup.
6. Check Unsloth Desktop/Studio local API availability and model resource requirements.
7. Create local config from `.env.example`.
8. Apply database migrations.
9. Run dependency, connectivity and safety diagnostics.
10. Print a clear readiness report.

No script may silently download or execute untrusted binaries. Ask for operator confirmation before installing services or downloading large model weights.

## 4. Startup and shutdown

Provide PowerShell scripts:
- `scripts/install.ps1`
- `scripts/doctor.ps1`
- `scripts/start.ps1`
- `scripts/stop.ps1`
- `scripts/test.ps1`

Scripts must be idempotent where possible, check exit codes and produce useful logs. Start order: PostgreSQL, local model runtime, backend/workers, then dashboard. MT5 must be verified before execution is enabled.

Shutdown order: disable new cycles/orders, persist state, reconcile in-flight orders, stop workers/API, then optional infrastructure services.

## 5. Configuration and secrets

Commit only `.env.example`. Ignore `.env`, database files, model weights, logs, artifacts, caches, credentials and terminal data directories. Use Windows Credential Manager or environment variables for secrets. Provide safe defaults and validation.

## 6. Diagnostics

The doctor command reports CPU/RAM/GPU/storage, Python/dependency status, PostgreSQL health, Unsloth local-model health, MT5 terminal/account mode, symbol availability and execution safety status. Never print passwords or tokens.

## 7. Backup and recovery

Document database backup/restore, model/artifact backup, config backup without secrets, and recovery after power loss. On restart, reconcile broker state before enabling any new order. Default after unexpected shutdown: execution disabled pending health check.

## 8. Operator-approved Windows delivery and update requirements (D8)

The v1 product is an installable Windows 11 application. The updater is a first-class deployment component, not a manual reinstall procedure.

- Keep application binaries/code separate from persistent user data, PostgreSQL data, configuration, logs, model weights and user artifacts. Updates must never overwrite/delete these persistent assets.
- Use versioned release packages. Verify package integrity before applying an update; do not execute untrusted downloads silently.
- Provide an operator-visible update check/download/apply flow. Do not silently force updates. Secrets and broker credentials must never be embedded in packages or source control.
- Before schema changes, verify compatibility and create a recoverable database backup. Track migration versions explicitly; migrations must be repeatable or safely fail without corrupting data.
- Stop new orchestration cycles and enter a safe maintenance state before updating. Do not replace files while services are using them or while a critical demo-trading operation is in progress. Reconcile in-flight broker operations before maintenance.
- Apply updates in controlled stages: validate package, back up persistent state, stop services, stage/swap application version, run migrations, health-check, then restart. On failure, restore the previous application version where feasible and retain/restore data using the documented recovery procedure.
- Support incremental bug-fix and feature releases without uninstalling the whole system or repeating initial setup. A full installer is acceptable for first installation or exceptional recovery only.
- Acceptance tests must cover successful incremental update, interrupted update, invalid/corrupt package, migration failure, rollback, preservation of configuration/secrets/data, and attempted update while the system is not in a safe maintenance state.

## 9. PostgreSQL-only v1 infrastructure

PostgreSQL is the required database and durable-queue backend. Use a PostgreSQL-backed job queue plus an in-process scheduler. Redis is not installed, configured, health-checked or required by v1. TimescaleDB is optional and must not block installation or operation.

## 10. Supervisor and manual-analysis data preservation

Backup/restore and incremental update procedures must include immutable decision snapshots, supervisor reviews/findings/recommendations, candidate evaluation reports, human approval records and the manual ChatGPT analysis journal. Keep these records in persistent application data, not the replaceable application directory. Restore tests must verify linkage between analysis inputs, frozen decisions, later outcomes and versioned artifacts.


## 11. M3 — MT5 demo read-only commissioning

1. Install MetaTrader 5 and open the terminal. Log in manually to the intended demo account. Do not put the broker password in `.env`.
2. In MT5, open **Tools → Options → Charts** and set **Max. bars in chart** to the largest supported value/Unlimited. Restart MT5 if the setting requires it.
3. In the project venv, install the MT5 Python package: `python -m pip install MetaTrader5`.
4. Copy `.env.example` to `.env`. Set `MT5_DEMO_LOGIN` and `MT5_DEMO_SERVER` to the exact values shown by the terminal. Set `MT5_TERMINAL_PATH` only if automatic terminal discovery is not correct. Keep `TRADING_MODE=demo` and `LIVE_TRADING_ENABLED=false`.
5. Run `python -m scripts.mt5_readonly_doctor`. It must report `demo_identity_verified=true` and the expected broker symbols. A mismatch or unknown account mode is a hard failure.
6. Run a small history probe first: `python -m scripts.mt5_readonly_doctor --symbol EURUSD --timeframe H1 --max-bars 200000`. Confirm the oldest/newest timestamps and terminal limit.
7. Apply PostgreSQL migrations after taking a verified backup: `alembic upgrade head`.
8. Run the full history import: `python -m scripts.mt5_history_sync --symbols EURUSD,XAUUSD,BTCUSD --timeframes M1,M5,M15,M30,H1,H4,D1,W1 --max-bars 2000000`. Review the report and database row counts before repeating a large import.
9. Export a verified database history slice when needed: `python -m scripts.mt5_history_export --symbol EURUSD --timeframe M5 --output exports\\eurusd_m5.csv`. Existing files are protected unless `--overwrite` is supplied.\n10. For the local read API, generate a token using `python -c "import secrets; print(secrets.token_urlsafe(48))"`, store it only in local `.env` as `MT5_READ_API_TOKEN`, then run `python -m scripts.mt5_read_api`. It binds to loopback only.

**Pass criteria:** exact configured demo login/server verified; symbol discovery matches the terminal; quote and bar timestamps are UTC; history coverage is recorded per symbol/timeframe; repeated synchronization adds no duplicate rows; API rejects missing/invalid bearer tokens and all write methods; no external network bind is possible.

**Not covered by M3:** placing, modifying or closing orders; reading positions as an execution precondition; real-money account access; unattended monitoring; Windows installer/update commissioning. Do not treat successful mock/CI tests as proof of real broker connectivity.


## 12. Agent 3 — scheduled news collection

Agent 3 is a one-shot worker. On Windows 11, use Windows Task Scheduler rather than keeping a Python process alive indefinitely.

1. Complete PostgreSQL setup and migrations, then verify the project environment can run `python -m scripts.news_collect --help`.
2. Open **Task Scheduler → Create Task**. Use a descriptive name such as `AI Trading System — News Collection`.
3. Configure a trigger at the desired cadence (the recommended starting interval is 15 minutes). Avoid overlapping instances; set the task policy to **Do not start a new instance** when one is already running.
4. Set the action to start the project's virtual-environment Python executable, with arguments `-m scripts.news_collect --retry-attempts 2 --retry-backoff-seconds 1`.
5. Set **Start in** to the repository root so `config/news_sources.toml` resolves consistently. Run under the Windows account that has access to the local PostgreSQL service and project directory.
6. Run the task manually once and inspect its Last Run Result and output/logging configuration before enabling the recurring trigger.

Transport retries are bounded and apply only to network failures and retryable HTTP responses (408, 425, 429 and 5xx). Invalid XML, unsafe redirects, invalid configuration and oversized payloads are not retried. The worker remains idempotent: repeating a successful collection does not create duplicate article revisions when content is unchanged. The scheduler must not be configured to launch overlapping worker instances.


## 13. Agents 3–4 — news ingestion and local analysis

Run the two stages separately so ingestion failures and model-analysis failures remain distinguishable:

- Collect configured RSS/Atom feeds: `python -m scripts.news_collect --retry-attempts 2 --retry-backoff-seconds 1`
- Analyze all news revisions visible at the current UTC time with the configured local model: `python -m scripts.news_intelligence_analyze`
- Reproduce a historical point-in-time analysis: `python -m scripts.news_intelligence_analyze --as-of 2026-12-23T08:00:00Z`
- Restrict analysis to selected stable article keys: `python -m scripts.news_intelligence_analyze --article-keys "source:key1,source:key2"`

The analysis command reads only revisions visible at its as-of cutoff, persists append-only model assessments and reuses an existing assessment only when both the model version and sanitized source-metadata hash match. It uses the configured local OpenAI-compatible endpoint; no cloud fallback is enabled. Keep the local model service available before running Agent 4.

## 14. Authenticated local operator workspace

The operator workspace requires local dashboard credentials before startup. Do not leave the password hash or session secret blank.

1. Install the workspace dependencies: `python -m pip install -e ".[dev,workspace]"`.
2. Copy `.env.example` to `.env` if this has not already been done.
3. Generate a password verifier interactively: `python -m scripts.create_dashboard_password_hash`. The password is not echoed and only the scrypt verifier is printed. Put that value in `DASHBOARD_PASSWORD_HASH`.
4. Generate a session-signing secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Store the output in `DASHBOARD_SESSION_SECRET`.
5. Set `DASHBOARD_USERNAME` to the local operator account name. Keep `DASHBOARD_COOKIE_SECURE=false` for the default loopback HTTP setup; set it to `true` only when the workspace is served through HTTPS.
6. Confirm `APP_HOST=127.0.0.1`, configure PostgreSQL and the local LLM endpoint, then run `alembic upgrade head`.
7. Start the workspace with `python -m scripts.run_operator_workspace` and open `http://127.0.0.1:8000`.

All workspace API routes require a valid signed, time-limited session cookie. Login attempts are rate-limited. State-changing requests require the CSRF token returned by login or `GET /auth/session` in the `X-CSRF-Token` header. The session cookie is HttpOnly and SameSite=Strict. Logout clears the local session cookie. The service rejects non-loopback client connections and the launcher refuses non-loopback bind addresses.

The initial dashboard provides authenticated sign-in, a read-only overview and data views for agent queue/checkpoint activity, market records, news revisions and assessments, forecasts, proposals and linked risk decisions, daily risk state, execution events, walk-forward evaluations, research artifacts, Supervisor reviews, audit events and non-secret settings. Per-agent runtime telemetry, broker identity, local-model health and orchestrator readiness are explicitly reported as not persisted, not verified or not connected until their real adapters are wired. Charts, operator lifecycle controls and mutating settings remain separate implementation work. This workspace exposes no order-placement endpoint. Agent 7 remains the only order submitter and Agent 8 remains the independent risk gate.

