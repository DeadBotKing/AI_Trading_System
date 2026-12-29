# Test and Acceptance Matrix — AI Trading System

**Inspection baseline:** fc76faea8b967058559e853021495a69f3b748dc  
**Purpose:** trace major product requirements to source, automated tests, CI and external acceptance evidence.  
**Status:** repository-level traceability baseline; this is not a claim that every row is accepted.

## 1. Status vocabulary

- **Code/test mapped:** source and relevant automated test paths identified.
- **CI verified:** required CI job passed at the cited commit/run.
- **Target pending:** requires real Windows/MT5/local-model/database operation beyond CI.
- **Blocked:** requires operator approval, external terms, hardware or a missing product decision.
- **Not implemented:** required capability is not present in the inspected source tree.

A test file's existence does not prove every case passes. Verify its assertions and run the test at the current commit. The workflow path scopes are in `.github/workflows/ci.yml`.

## 2. CI baseline

At code baseline `fc76faea8b967058559e853021495a69f3b748dc`, GitHub Actions run [52460492119](https://github.com/DeadBotKing/AI_Trading_System/actions/runs/52460492119) completed successfully.

| Job | Result | What it establishes |
|---|---|---|
| Windows Python 3.11 quality | Success | Unit tests, dashboard JS syntax, configured Ruff scopes, strict mypy scopes |
| Windows Python 3.12 quality | Success | Same checks |
| Windows Python 3.13 quality | Success | Same checks |
| PostgreSQL migrations/integration | Success | PostgreSQL 17 migration to head and `tests/test_postgres_migrations.py` |

Each Windows Python job passed **509 tests with 17 PostgreSQL-only skips**; the dedicated PostgreSQL 17 job passed **17 integration tests** and applied migrations to head. Ruff lint/format, strict mypy and dashboard JavaScript checks passed. CI does not establish real MT5 connectivity, broker session schedules, Unsloth model quality, installer/update behavior or restore acceptance.

## 3. Requirement-to-evidence map

| Area / requirement | Main source paths | Main test paths | External/target evidence still needed |
|---|---|---|---|
| Shared schemas, UTC and safety contracts | `app/domain/contracts.py`, `app/domain/enums.py`, `app/core/safety.py` | `tests/test_domain_contracts.py`, `tests/test_safety.py` | Review semantic units and compatibility for each schema change |
| Database models, repositories, UoW | `app/data/models.py`, `repositories.py`, `unit_of_work.py`, `db.py` | `tests/test_repositories.py`, `tests/test_postgres_migrations.py` | Backup/restore on target database |
| Point-in-time selection and snapshot integrity | `app/data/point_in_time.py`, `snapshots.py`, `quality.py` | `tests/test_point_in_time.py`, `tests/test_snapshot.py`, `tests/test_data_quality.py` | Independent leakage review against real historical datasets |
| Agent 01 MT5 read-only data | `app/adapters/mt5/client.py`, `read_api.py`, `app/agents/agent_01_market_data/collector.py`, `app/services/mt5_data_bridge.py`, `app/services/broker_time.py`, `app/services/mt5_timestamp_repair.py` | `tests/test_mt5_read_only.py`, `tests/test_mt5_read_api.py`, `tests/test_mt5_timestamp_repair.py`, relevant cases in `test_agents_m4.py` | Real Alpari demo terminal, exact symbols/contracts, UTC-vs-terminal comparison, legacy bar/tick database repair review, reconnect/restart and history-coverage report; session-window calendar remains unavailable from a documented Python binding |
| Agent 02 quant features | `app/agents/agent_02_quant_analysis/indicators.py`, `service.py` | `tests/test_quant_analysis_service.py`, `test_ichimoku_features.py`, `test_point_in_time.py` | Independent numerical review and target dataset replay |
| Agent 03 news collection | `app/agents/agent_03_news_collector/`, `config/news_sources.toml` | `tests/test_agents_m4.py`, `test_agent_03_runner_fault_isolation.py`, PostgreSQL tests | Operator approval of each source's terms, rate limits and production use |
| Agent 04 local news analysis | `app/agents/agent_04_news_intelligence/`, `app/adapters/llm/` | `tests/test_agents_m4.py`, `test_local_llm_provider.py`, `test_local_llm_factory.py` | Unsloth runtime health, model identity, Persian/English quality, latency, canonical symbol mapping and calibration |
| Agent 05 forecasts | `app/agents/agent_05_forecasting/` | `tests/test_agent_05_forecasting.py`, `test_agent_05_statistical.py`, `test_agent_05_calibration.py`, `test_agent_05_local_model.py`, `test_forecast_repository.py` | Out-of-sample forecast performance, sample adequacy and target runtime benchmark |
| Agent 06 decision | `app/agents/agent_06_decision/` | `tests/test_agent_06_decision.py`, `test_agent_06_local_assessment.py`, `test_agent_06_proposal.py`, `test_agent_06_scenario_consensus.py`, `test_agent_05_06_pipeline.py` | Full proposal/abstention acceptance against approved decision policy |
| Agent 07 execution | `app/agents/agent_07_execution/`, `app/adapters/mt5/execution.py` | `tests/test_agent_07_execution.py`, `tests/test_mt5_execution.py` | Explicit M8/operator authorization, demo-only target tests and broker reconciliation; do not activate before gate |
| Agent 08 risk | `app/agents/agent_08_risk_portfolio/` | `tests/test_agent_08_risk_account_state.py`, `test_agent_08_risk_portfolio.py`, PostgreSQL tests | Broker-specific contract/currency conversion and risk-limit acceptance on demo account |
| Agent 09 research | `app/agents/agent_09_research_learning/` | `tests/test_agent_09_candidate_generator.py`, `test_agent_09_research_learning.py` | Reproducible candidate lifecycle, no active config mutation and approval evidence |
| Agent 10 evaluation | `app/agents/agent_10_testing_evaluation/`, `app/backtesting/`, `docs/BACKTESTING_PROTOCOL.md` | `tests/test_agent_10_simulation.py`, `test_agent_10_walk_forward.py` | Independent leakage audit, realistic cost model, untouched final holdout and reproducible reports |
| Master Supervisor | `app/agent_workspace/` | `tests/test_master_supervisor.py`, `test_supervisor_structured_reviews.py`, `test_agui_workspace.py` | Review-quality acceptance and verification of no risk/execution authority |
| Dashboard security/read APIs | `app/dashboard/`, `app/agent_workspace/server.py` | `tests/test_dashboard_auth.py`, `test_dashboard_overview.py`, `test_dashboard_queries.py`, `test_agui_workspace.py` | Windows browser/session review; confirm loopback-only network posture |
| FSM and durable queue | `app/orchestration/state_machine.py`, `app/data/queue.py`, `checkpoint_store.py` | `tests/test_state_machine.py`, `test_checkpoint_persistence.py` | Crash/restart and concurrent-worker acceptance under operational load |
| Packaging and updates | `pyproject.toml`, `docs/WINDOWS_DEPLOYMENT.md` | No complete installer/updater test suite identified | **Not implemented at baseline:** installer, incremental updater, safe rollback and full target-machine restore flow |

## 4. Mandatory acceptance evidence by release gate

### 4.1 Code and CI gate

- [ ] Current commit is the named source baseline.
- [ ] Full unit suite passes on supported Python versions.
- [ ] PostgreSQL migrations upgrade fresh DB to head.
- [ ] PostgreSQL integration and append-only guards pass.
- [ ] Ruff lint/format and strict mypy pass for configured scopes.
- [ ] Dashboard JavaScript syntax check passes.
- [ ] Security review confirms secrets absent and no safety gate weakened.

### 4.2 Target Windows environment gate

- [ ] Python environment installs from a clean checkout.
- [ ] PostgreSQL service starts; migration and backup/restore are verified.
- [ ] MT5 read-only doctor verifies exact demo identity, terminal path/build and package version.
- [ ] Real broker symbol/timeframe/history coverage and contract metadata are measured.
- [ ] Broker UTC epoch handling is compared with terminal timestamps; broker-local time is display-only.
- [ ] Legacy MT5 bar/tick timestamp repair dry-run is reviewed and, if applicable, applied after backup.
- [ ] Local Unsloth endpoint and selected model identity are verified.
- [ ] Model quality, response schema reliability, latency and resource consumption are benchmarked.
- [ ] Dashboard login, CSRF, session expiry and loopback restriction are exercised in a real browser.
- [ ] Unexpected shutdown/restart and durable queue recovery are tested.
- [ ] Update/rollback is accepted only when the updater has actually been implemented.

### 4.3 Trading execution gate

- [ ] Explicit operator approval of M8 recorded.
- [ ] Agent 08 limits, account snapshot, contract metadata, currency conversion and single-use approval behavior accepted.
- [ ] Agent 07 revalidates demo identity and all broker constraints immediately before submission.
- [ ] Protective SL and uncertain-submission reconciliation accepted on demo.
- [ ] Kill switch, restart and duplicate submission scenarios accepted.
- [ ] No live account or live credentials used.

Until every execution gate is met, execution remains disabled. Presence of Agent 07 code or passing mock tests is not authorization.

## 5. Change-level traceability template

For each new requirement, add a row with:
- Requirement ID and approved statement.
- Implementation source file/class/method.
- Contract/schema version and database migration if applicable.
- Positive, negative, boundary and regression tests.
- CI workflow run and commit.
- Target-machine evidence (operator, date, sanitized log/report reference).
- Status and unresolved limitations.

## 6. Relationship to completion checklist

This matrix is a navigation/traceability aid. `docs/PROJECT_COMPLETION_CHECKLIST.md` remains the detailed project status ledger. If a matrix row and checklist disagree, stop and reconcile evidence; do not silently overwrite the more conservative status.
