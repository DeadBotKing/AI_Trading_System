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