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
6. Check Ollama availability and model resource requirements.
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

The doctor command reports CPU/RAM/GPU/storage, Python/dependency status, PostgreSQL health, Ollama/model health, MT5 terminal/account mode, symbol availability and execution safety status. Never print passwords or tokens.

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
