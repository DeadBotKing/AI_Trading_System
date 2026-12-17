# Windows 11 Deployment Guide

## 1. Target

Single Windows 11 workstation. Exact CPU/GPU/VRAM/storage are not yet known; installer diagnostics must detect hardware and avoid assuming GPU acceleration.

## 2. Runtime strategy

Use a reproducible Python environment with pinned dependencies. Prefer Windows-native Python/MT5 integration. PostgreSQL and Redis may run through Docker Desktop/WSL2 if compatible, or through documented native alternatives. Do not assume Docker is installed.

MT5 terminal must be installed and configured by the operator with a demo account. The application must never ask the user to place broker credentials in source files.

## 3. Setup wizard

The setup script should:
1. Check Windows version/architecture.
2. Detect CPU, RAM, GPU/VRAM and free disk.
3. Check Python version and create a virtual environment.
4. Check MT5 terminal installation and Python package compatibility.
5. Check PostgreSQL/TimescaleDB and Redis availability or offer documented installation options.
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

Scripts must be idempotent where possible, check exit codes and produce useful logs. Start order: database/cache, local model runtime, backend/workers, then dashboard. MT5 must be verified before execution is enabled.

Shutdown order: disable new cycles/orders, persist state, reconcile in-flight orders, stop workers/API, then optional infrastructure services.

## 5. Configuration and secrets

Commit only `.env.example`. Ignore `.env`, database files, model weights, logs, artifacts, caches, credentials and terminal data directories. Use Windows Credential Manager or environment variables for secrets. Provide safe defaults and validation.

## 6. Diagnostics

The doctor command reports CPU/RAM/GPU/storage, Python/dependency status, database/cache health, Ollama/model health, MT5 terminal/account mode, symbol availability and execution safety status. Never print passwords or tokens.

## 7. Backup and recovery

Document database backup/restore, model/artifact backup, config backup without secrets, and recovery after power loss. On restart, reconcile broker state before enabling any new order. Default after unexpected shutdown: execution disabled pending health check.