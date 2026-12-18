# Roadmap & Acceptance Criteria

## Phase 0 — Specification baseline
- All product scope and agent responsibilities documented.
- Repository contains no secrets.
- Unresolved assumptions are listed.

## Phase 1 — Foundation
- Reproducible Python environment and pinned dependencies.
- CI runs lint, type checks and unit tests.
- Configuration validation and structured logging work.
- Demo-only guard rejects unknown/live account states.

## Phase 2 — Data and analysis
- MT5 read-only connection works on target Windows machine.
- Actual broker symbols and contract specifications are discovered, not guessed.
- Data quality checks identify gaps, duplicates and stale quotes.
- Agents 1–4 pass schema and integration tests.

## Phase 3 — Forecast and decision
- Forecast baselines beat or are compared transparently against naive baselines.
- Walk-forward validation is reproducible.
- Decision engine supports BUY/SELL/HOLD/NO_TRADE and rejects stale/inconsistent inputs.

## Phase 4 — Research and evaluation
- Agent 10 can replay sequentially with point-in-time access.
- Future market/news records are inaccessible to evaluated agents.
- Frozen predictions are persisted before outcome reveal.
- Cost-aware simulation uses broker metadata and clearly labelled assumptions.
- Final holdout is inaccessible to Agent 9.

## Phase 5 — Risk and demo execution
- Agent 8 enforces all limits and produces exact-payload approval.
- Agent 7 is the only order-submission component.
- Duplicate, timeout, partial-fill and restart scenarios are tested.
- Demo identity is checked before every order.
- Live account and ambiguous account states are rejected.
- SL acceptance/protection is verified.

## Phase 6 — Dashboard and Windows commissioning
- Dashboard binds to loopback by default.
- All operator controls use backend authorization and audit events.
- Windows setup/doctor/start/stop scripts work on the target PC.
- Backup/restore and unexpected-shutdown recovery are tested.
- Full end-to-end demo test passes with a broker demo account.

## Release gate

Do not call v1 ready until:
1. All critical safety tests pass.
2. All point-in-time/leakage tests pass.
3. Agent 10 reports reproducible metrics and costs.
4. Demo-only enforcement is verified.
5. The target Windows 11 machine completes commissioning.
6. Operator documentation and rollback procedures exist.

Passing a backtest is not proof of future performance. No live trading is in v1.

## Phase 0A — Decision reconciliation (documentation gate)

- D1–D9 operator decisions are propagated consistently into the baseline specifications.
- PostgreSQL-only v1 infrastructure is unambiguous: no Redis installation, dependency or health check; TimescaleDB remains optional.
- CPU-only inference is an accepted baseline; GPU acceleration is optional and capability/benchmark gated.
- Ten agents remain independent while using shared local inference with bounded queues/concurrency.
- Dashboard loopback, authentication and LAN opt-in policy are explicit.
- Backtest history target/fallback policy is explicit and reports actual broker coverage.
- Windows installer/updater requirements preserve user data/configuration and include backup, migrations, integrity verification, safe maintenance state and rollback tests.

## Phase 6A — Windows installer and update acceptance (D8)

Before v1 release, verify on the target Windows 11 machine:
- First install creates a clean, documented application/data directory layout and does not place secrets in the application package.
- Incremental update installs a bug-fix/feature release without uninstalling or repeating initial setup.
- User data, PostgreSQL data, configuration, credentials, model files, logs and artifacts survive updates unchanged unless a documented migration explicitly changes them.
- Package integrity failure prevents installation.
- A pre-migration backup is created and migration versions are tracked; a migration failure leaves the system recoverable.
- Interrupted update and failed health-check scenarios recover to the prior application version where feasible without losing persistent data.
- Update is blocked/deferred unless the orchestrator reports a safe maintenance state and in-flight broker operations are reconciled.
- Restore procedure is tested, not merely documented.

## Phase 6B — Security acceptance (D6)

- Dashboard requires username/password; plaintext passwords are never stored.
- API/UI bind to loopback by default and LAN access is off unless explicitly enabled.
- Session protections, CSRF where applicable, server-side authorization and audit events are tested.

## Phase 2A — Data coverage acceptance (D7)

- MT5 discovery records actual maximum available history per instrument/timeframe.
- Target is at least three years; if less exists, tests use maximum usable broker history and report sample constraints without fabricating or silently merging data.