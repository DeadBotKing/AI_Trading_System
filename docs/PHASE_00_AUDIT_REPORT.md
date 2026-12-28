# Phase 00 Audit Report — Repository and Execution Baseline

**Audit date:** 2026-12-29  
**Repository:** DeadBotKing/AI_Trading_System  
**Branch:** main  
**Audited code baseline:** 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5  
**Result:** Source/test baseline reconciled; external target and governance actions are recorded as open blockers. This is not a product-release approval.

## 1. Repository integrity

- Default branch is main.
- Recursive tree is complete (not truncated): 243 paths.
- Inventory: 116 app/ paths, 47 Python test files, 10 Alembic revisions, 40 documentation files, 13 scripts and one CI workflow.
- The source contains all ten agent namespaces, MT5 read-only and demo execution adapters, local OpenAI-compatible inference, PostgreSQL repositories/UoW/queue, point-in-time snapshots, persisted FSM, Supervisor/AG-UI and local dashboard.
- The seven non-main refs (three stale feature/docs refs and four archive/pre-consolidation refs) are all zero commits ahead of main. No unique work was found outside main. The stale refs cannot be deleted with the available repository integration and remain a GitHub cleanup item.
- Draft PR #2 is still open and targets an old docs branch rather than main; both its base and head are behind main. Do not merge it as-is. Closing it is an operator decision.
- Branch metadata reports main.protected=false; branch protection/ruleset configuration could not be inspected or changed through the available GitHub connection.
- Repository is public and has no license file/metadata while pyproject.toml describes the project as proprietary. Resolve before accepting external contributions or redistribution.

## 2. Source, test and migration baseline

The ten migrations were inspected individually and form one linear Alembic chain:

~~~text
0001_m2
  -> 0002_m3_bar_fields
  -> 0003_broker_time_metadata
  -> 0004_quant_feature_immutability
  -> 0005_risk_approval_tokens
  -> 0006_daily_risk_state
  -> 0007_forecast_provenance
  -> 0008_instrument_contract_history
  -> 0009_audit_append_only
  -> 0010_news_assessment_immutable
~~~

The current workflow:
- Windows Python 3.11, 3.12 and 3.13: dependency install, pytest, dashboard JS syntax, Ruff lint, Ruff format and strict mypy.
- Ubuntu/PostgreSQL 17: clean Alembic upgrade and PostgreSQL migration/integration tests.

Evidence:
- Code baseline CI 52128938700, commit 62a788237bcf8dc12f6868bc99f4bf2d5e5bc4b3: 475 passed / 16 skipped on each Windows Python version; PostgreSQL integration 16 passed; Ruff, strict mypy (65 source files) and dashboard JS checks passed.
- CI run 52392646352, commit 471fe3e9fb7e51f66dc71b25ae611e32b187d4a5: all four configured jobs succeeded. The connector returned job/step conclusions but not pytest counts for this run.\n- After Phase 00 documentation reconciliation and narrowing push triggers to main, the latest docs/workflow commit 84e563b6cb9429ef66f3772c3d795c42fbf5a422 has CI run 52395198399 still pending with no jobs exposed yet. It is not reported as green. The application/test/migration source is unchanged; the previous successful CI is the last verified code baseline.
- A compare of the code baseline to the audited branch shows only documentation changes; no application/test/migration source changed in between.

## 3. Security and product decisions

Confirmed in current source/docs:
- v1 instruments: EURUSD, XAUUSD and BTCUSD; actual broker aliases are discovered from MT5.
- Demo-only; live-money trading prohibited.
- Agent 01 and the MT5 read API are read-only.
- Agent 08 is deterministic risk authority; Agent 07 is the only order submitter and requires a one-use payload-bound risk approval.
- Local inference target is Unsloth Desktop/Studio through the OpenAI-compatible API; no Ollama dependency or cloud fallback.
- PostgreSQL is mandatory; Redis is not a v1 dependency.
- CPU-first, GPU optional.
- Agent 09 proposes; Agent 10 evaluates; operator approves promotion.
- Historical evaluation must be point-in-time and chronological with a sealed final holdout.

The master specification had a stale Ollama-candidate row. It has been aligned with the later approved Unsloth decision. Historical implementation-plan notes are retained and explicitly superseded by decision B.83.

## 4. Checklist reconciliation

The detailed checklist has been reconciled at source/test level for the Agent 05–10, Supervisor, dashboard and operational areas. It now distinguishes implemented/tested slices from partial integration, absent features and external blockers.

The reconciled checkbox counts are 156 VERIFIED COMPLETE, 51 IN PROGRESS/PARTIAL, 50 NOT IMPLEMENTED, 13 BLOCKED and 73 NOT AUDITED/OPEN. These are checkbox counts, not a product-completion percentage. A task marked implemented/tested is not automatically target-verified or operator-approved.

## 5. Confirmed implementation boundaries

- Agent 05 has baseline/statistical forecasts, local scenario forecasts, immutable persistence and calibration evaluation. It does not yet demonstrate that ML/DL/local-model forecasting beats baselines out of sample; news fusion and drift monitoring remain open.
- Agent 06 creates deterministic multi-timeframe decisions and proposals. The local LLM explainer cannot override the deterministic action. Full Agent 04 news fusion and calibrated signal confidence remain open.
- Agent 09 creates content-addressed research artifacts and gated candidates with evidence/cutoff validation. Full loss attribution and recurring-pattern analysis remain open.
- Agent 10 has chronological walk-forward replay, freeze-before-score, sealed holdout, hash validation and a cost model including spread, slippage, commission and swap. The agreed $100 reference run and broader execution realism/benchmarking remain open.
- Agent 08 has Decimal sizing, account/daily state, exposure/margin/pending-order checks and payload-bound single-use approvals. Correlation policy and target-account acceptance remain open.
- Agent 07 has a one-shot demo execution service, risk-token consumption, preflight/OrderCheck and protective-stop verification. Its activation remains unauthorized.
- Supervisor review/evidence workflows exist, but the complete ten-agent scheduler and resource/cancellation orchestration are not implemented.
- Dashboard auth, CSRF, loopback restrictions, overview/query services and JS syntax checks exist; the full charting/trading/reporting UI is not implemented.
- No complete Windows installer/updater/service manager or automated backup/restore manager exists in the checked-in scripts.

## 6. External blockers and required owner action

| ID | Open item | Required action |
|---|---|---|
| P0-01 | Real MT5 commissioning | Operator runs the read-only doctor/history sync on target Windows and records sanitized account, symbol, contract and coverage evidence. |
| P0-02 | Unsloth/model acceptance | Operator installs selected Unsloth runtime/model and records identity, latency, resource use and fixed-set Persian/English quality results. |
| P0-03 | News permissions | Operator approves each feed's current terms, rate limits and production use. |
| P0-04 | Forecast/risk acceptance | Complete independent out-of-sample Agent 05/06 evaluation and Agent 08 target-demo risk scenarios. |
| P0-05 | Execution activation | Keep Agent 07 disabled until explicit operator authorization; never test against a live account. |
| P0-06 | Windows deployment | Implement and test installer, update, rollback and diagnostics. |
| P0-07 | Recovery | Implement backup automation and perform isolated restore/rollback tests. |
| P0-08 | GitHub governance | Remove stale branch refs/close obsolete PR #2 if approved; configure main protection and required status checks. |
| P0-09 | Licensing | Add a license or explicit no-license policy consistent with public visibility and proprietary intent. |
| P0-10 | Security/operations | Run dependency/secret-history scan, long-duration stability and target-hardware performance tests. |

## 7. Phase 00 exit decision

The repository inventory, code/test baseline, migration graph, CI evidence, product decisions, stale-document conflict and external blockers are recorded. The checklist now separates source-verified work from partial, absent and externally blocked requirements. No target-only requirement is falsely marked complete.

**Phase 00 is complete as a repository audit and execution baseline.** The product remains in development; the next eligible engineering phase is Phase 01, subject to the roadmap's entry criteria and the operator's authorization. No live-money trading is authorized.
