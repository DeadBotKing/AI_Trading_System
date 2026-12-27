# Agent Implementation Reference

**Repository baseline:** DeadBotKing/AI_Trading_System  
**Source inspection baseline refreshed:** 03d2a91d820ea564d2007c60d8bc42ab6168e0de  
**Purpose:** source-derived map of the implemented agent service boundaries for a developer unfamiliar with the code.

> This reference records public classes and entry points that were inspected in the source at the baseline commit. It is not a replacement for reading the implementation. Private helpers are intentionally omitted unless they define a critical boundary. Before changing a signature, re-fetch main, inspect all call sites and tests, and update this reference in the same change.

## 1. Cross-agent contracts

### 1.1 Shared domain contracts

Source: app/domain/contracts.py

Observed shared types include:
- ContractModel — shared Pydantic base model.
- AgentEnvelope — common envelope with UTC validation.
- NewsArticleContent, NewsSourceProvenance, NewsArticleContentV2 — article and provenance contracts.
- MarketQuote — quote contract with UTC, broker-time and spread validation.
- TradeDecision — decision/proposal contract with expiry and price-level validation.
- RiskDecision — risk result contract with approval-expiry validation.

Observed validation methods include:
- AgentEnvelope.utc_only(cls, value: datetime | None) -> datetime | None
- NewsSourceProvenance.terms_reference_must_be_https(cls, value: str) -> str
- NewsArticleContentV2.published_time_must_be_utc(cls, value: datetime) -> datetime
- NewsArticleContentV2.article_url_must_be_absolute_https(cls, value: str | None) -> str | None
- NewsArticleContentV2.content_sha256(self) -> str
- MarketQuote.utc_only(cls, value: datetime) -> datetime
- MarketQuote.broker_time_must_be_aware(cls, value: datetime | None) -> datetime | None
- MarketQuote.valid_spread(self) -> MarketQuote
- TradeDecision.expiry_utc_only(cls, value: datetime | None) -> datetime | None
- TradeDecision.validate_levels(self) -> TradeDecision
- RiskDecision.approved_result_has_expiry(self) -> RiskDecision

The full fields, enums, constraints and serialization rules are defined in the source. Do not copy field lists into a second schema without checking the actual Pydantic models.

### 1.2 Data access and point-in-time rules

Source paths:
- app/data/point_in_time.py
- app/data/snapshots.py
- app/data/repositories.py
- app/data/unit_of_work.py
- app/data/models.py
- app/data/quality.py

All historical consumers must use the approved as-of query/snapshot path. Do not create a shortcut query that returns the latest record regardless of availability time. Preserve immutable snapshot identity and content-hash validation. Network/broker fetches must not run inside caller-owned database transactions.

---

## 2. Agent 01 — Market Data Collector

**Primary source:** app/agents/agent_01_market_data/collector.py  
**Adapter boundary:** app/adapters/mt5/client.py and app/adapters/mt5/read_api.py  
**Service boundary:** app/services/mt5_data_bridge.py  
**Main tests:** tests/test_mt5_read_only.py, tests/test_mt5_read_api.py, tests/test_agents_m4.py, tests/test_postgres_migrations.py

### Public service

Observed class: MarketDataCollector

Constructor:
~~~python
MarketDataCollector(
    client: Mt5ReadOnlyClient,
    *,
    audit_session_factory: sessionmaker[Session] | None = None,
)
~~~

Collection entry point:
~~~python
collect(
    session: Session,
    *,
    symbols: Sequence[str],
    timeframes: Sequence[Timeframe],
    max_bars: int = 2_000_000,
) -> tuple[HistoryIngestionReport, ...]
~~~

### Behavioral boundary

The collector obtains broker data and validates the batch before persistence. It records an audit lifecycle independently of the caller-owned market-data transaction so a later rollback does not erase the audit record. Successful staging is not the same as final commit; caller commit/rollback is observed and recorded. Preserve the read-only capability boundary.

### Required regression areas

Demo identity mismatch; terminal initialization/shutdown failure; fetch failure; mismatched symbol/timeframe/batch envelope; non-UTC/future timestamps; duplicate or reversed bars; terminal/request limits; multi-symbol rollback; caller commit/rollback; restart and retry behavior.

---

## 3. Agent 02 — Quantitative Analysis

**Primary sources:** app/agents/agent_02_quant_analysis/indicators.py and service.py  
**Main tests:** tests/test_quant_analysis_service.py, tests/test_ichimoku_features.py, tests/test_point_in_time.py

### Feature calculation

Observed constant: FEATURE_VERSION = quant-v5.

Observed public entry point:
~~~python
calculate_features(
    *,
    instrument: str,
    timeframe: Timeframe,
    bars: Sequence[PriceBar],
    as_of_utc: datetime,
    support_resistance_window: int = 20,
) -> QuantFeatureSet
~~~

The source contains deterministic SMA/EMA/MACD/RSI/ATR/ADX, confirmed swing/market-structure and Ichimoku calculations. Periods, warm-up behavior, missing values and exact alignment must be read from indicators.py and its tests; do not reimplement from memory.

### Persistence service

Observed class: QuantAnalysisService

Constructor:
~~~python
QuantAnalysisService(session: Session)
~~~

Observed entry points:
~~~python
load_closed_bars(
    *,
    instrument: str,
    timeframe: Timeframe,
    as_of_utc: datetime,
    availability_mode: MarketAvailabilityMode = "observed",
    replay_delay: timedelta = timedelta(seconds=2),
) -> tuple[PriceBar, ...]
~~~

~~~python
analyze(
    *,
    instrument: str,
    timeframe: Timeframe,
    as_of_utc: datetime,
    support_resistance_window: int = 20,
    availability_mode: MarketAvailabilityMode = "observed",
    replay_delay: timedelta = timedelta(seconds=2),
) -> QuantFeatureSet
~~~

~~~python
analyze_and_persist(
    *,
    instrument: str,
    timeframe: Timeframe,
    as_of_utc: datetime,
    support_resistance_window: int = 20,
    availability_mode: MarketAvailabilityMode = "observed",
    replay_delay: timedelta = timedelta(seconds=2),
    snapshot_manifest_version: str | None = "market-member-v1",
) -> PersistedQuantAnalysis
~~~

The service selects closed bars available at the requested as-of time and persists immutable feature/snapshot provenance. Preserve compatibility for legacy manifest versions; unsupported versions fail closed.

---

## 4. Agent 03 — News Collector

**Primary sources:** app/agents/agent_03_news_collector/service.py and runner.py  
**Configuration:** config/news_sources.toml  
**Main tests:** tests/test_agents_m4.py, tests/test_agent_03_runner_fault_isolation.py, tests/test_postgres_migrations.py

### Feed service functions

Observed entry points:
~~~python
fetch_feed_payload(
    config: NewsSourceConfig,
    *,
    timeout_seconds: float = 15.0,
    max_bytes: int = 2_000_000,
    fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
) -> bytes
~~~

~~~python
collect_feed(
    session: Session,
    config: NewsSourceConfig,
    *,
    ingested_at_utc: datetime | None = None,
    timeout_seconds: float = 15.0,
    max_bytes: int = 2_000_000,
    fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
) -> NewsIngestionReport
~~~

~~~python
ingest_feed(
    session: Session,
    config: NewsSourceConfig,
    payload: bytes,
    *,
    ingested_at_utc: datetime | None = None,
    max_payload_bytes: int = 2_000_000,
) -> NewsIngestionReport
~~~

~~~python
persist_articles(
    session: Session,
    config: NewsSourceConfig,
    articles: tuple[CollectedNewsArticle, ...],
) -> NewsIngestionReport
~~~

### Batch runner

Observed class: NewsCollectorRunner

Constructor:
~~~python
NewsCollectorRunner(
    session: Session,
    registry: NewsSourceRegistry,
    *,
    audit_session_factory: Callable[[], Session] | None = None,
)
~~~

Entry point:
~~~python
collect_all(
    *,
    ingested_at_utc: datetime | None = None,
    timeout_seconds: float = 15.0,
    max_bytes: int = 2_000_000,
    fetcher: Callable[[str, float, int, tuple[str, ...]], bytes] | None = None,
    retry_attempts: int = 2,
    retry_backoff_seconds: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> NewsCollectionBatchReport
~~~

The service uses HTTPS/host allowlists, bounded payloads, safe redirects, RSS/Atom parsing, stable article identity, publication/ingestion provenance, append-only revisions, retry classification and audit records. Per-host rate limiting is runner-instance scoped, not distributed across multiple processes. Long Retry-After delays are deferred rather than shortened. Operator approval of each source and its current terms/rate limits remains a separate gate.

---

## 5. Agent 04 — News Intelligence

**Primary sources:** app/agents/agent_04_news_intelligence/analysis.py and service.py  
**Provider:** app/adapters/llm/  
**Main tests:** tests/test_agents_m4.py, tests/test_local_llm_provider.py, tests/test_local_llm_factory.py

Observed classes:
- NewsIntelligenceOutput — provider-facing semantic result.
- NewsIntelligence — persisted/application-enriched result.
- NewsIntelligenceAnalyzer — validation, analysis and abstention boundary.
- NewsIntelligenceService — persistence and selection of analyzable articles.

Analyzer constructor:
~~~python
NewsIntelligenceAnalyzer(
    provider: NewsAnalysisProvider | None,
    *,
    model_version: str,
)
~~~

Analyzer entry point:
~~~python
analyze(
    *,
    article_key: str,
    title: str,
    text: str,
    assessed_at_utc: datetime | None = None,
    source_context: Mapping[str, Any] | None = None,
) -> NewsIntelligence
~~~

Persistence service:
~~~python
NewsIntelligenceService(session: Session, analyzer: NewsIntelligenceAnalyzer)
~~~

~~~python
analyze_available(
    *,
    as_of_utc: datetime,
    article_keys: list[str] | None = None,
) -> tuple[PersistedNewsAssessment, ...]
~~~

Provider-facing semantic fields are deliberately separated from application-owned provenance. Confidence is derived from uncertainty; provider claims of calibration/source reliability are not accepted as authoritative. Assessments are immutable. Re-read analysis.py for the exact schema version/taxonomy and evidence-span rules before changing prompts or models.

Open target acceptance includes Unsloth runtime health, model identity, latency, output quality, canonical instrument alias mapping and semantic calibration.

---

## 6. Agent 05 — Forecasting

**Primary sources:** app/agents/agent_05_forecasting/  
**Main tests:** tests/test_agent_05_forecasting.py, test_agent_05_statistical.py, test_agent_05_calibration.py, test_agent_05_local_model.py, test_forecast_repository.py

Observed modules:
- baseline.py
- statistical.py
- local_model.py
- calibration.py
- factory.py
- repository.py

Factory entry point:
~~~python
build_local_scenario_forecaster(
    environ: Mapping[str, str] | None = None,
) -> LocalScenarioForecaster
~~~

Statistical forecaster entry point:
~~~python
forecast(
    *,
    instrument: str,
    timeframe: Timeframe,
    bars: Sequence[PriceBar],
    as_of_utc: datetime,
    horizon_bars: int,
    data_quality_status: str | None = None,
) -> StatisticalForecast
~~~

Calibration service entry point:
~~~python
evaluate(
    observations: Sequence[ForecastCalibrationObservation],
    *,
    bins: int = 10,
    minimum_sample_size: int = 100,
) -> ForecastCalibrationReport
~~~

Observed version constants:
- MODEL_VERSION = log-return-gaussian-baseline-v1
- CALIBRATION_VERSION = scenario-calibration-v1

Read the source for forecast result contracts, minimum sample rules, quantile/range math and local-model behavior. Do not describe the forecasting system as fully accepted until the checklist and out-of-sample/target-runtime evidence are reconciled.

---

## 7. Agent 06 — Trading Decision

**Primary sources:** app/agents/agent_06_decision/  
**Main tests:** tests/test_agent_06_decision.py, test_agent_06_proposal.py, test_agent_06_local_assessment.py, test_agent_06_scenario_consensus.py, test_agent_05_06_pipeline.py

Observed decision constants:
- REQUIRED_TIMEFRAMES = ("M5", "M15", "H1")
- DECISION_VERSION = multi-timeframe-consensus-v3

Core decision function:
~~~python
decide(forecasts: Sequence[ForecastResult]) -> DecisionResult
~~~

Observed pipeline class: Agent05Agent06Pipeline

Constructor accepts a SQLAlchemy Session and injected ScenarioForecaster, optional LocalDecisionExplainer, ProposalPolicy, ForecastRepository, TradeProposalRepository and clock.

Run entry point:
~~~python
run(
    analyses: Mapping[Timeframe, PersistedQuantAnalysis],
    *,
    correlation_id: str,
    now_utc: datetime,
    quote: MarketQuote | None,
    horizon_minutes: int = 60,
) -> Agent05Agent06Run
~~~

The pipeline verifies the persisted quant analysis before forecasting/decision work. Preserve stale-input rejection, forecast provenance, proposal policy and explicit NO_TRADE behavior. Agent 06 must not size portfolio risk or submit orders.

---

## 8. Agent 07 — Execution

**Primary source:** app/agents/agent_07_execution/service.py  
**Adapter:** app/adapters/mt5/execution.py  
**Main tests:** tests/test_agent_07_execution.py, tests/test_mt5_execution.py

Observed class: Agent7ExecutionService

Constructor:
~~~python
Agent7ExecutionService(
    session_factory: sessionmaker[Session],
    mt5: Mt5ExecutionClient,
    *,
    token_service: RiskApprovalTokenService | None = None,
)
~~~

Execution entry point:
~~~python
execute(
    proposal: TradeDecision,
    raw_approval_token: str,
    expected_account: AccountSnapshot,
    *,
    now_utc: datetime,
) -> ExecutionOutcome
~~~

This API's existence does not authorize its activation. Execution remains disabled until M8/operator approval. Preserve exact risk-token consumption, demo identity checks, pre-submit validation, idempotency and uncertain-outcome reconciliation. Only this agent may submit orders.

---

## 9. Agent 08 — Portfolio and Risk

**Primary sources:** app/agents/agent_08_risk_portfolio/risk.py and approval.py  
**Related modules:** account_state.py and service.py  
**Main tests:** tests/test_agent_08_risk_account_state.py, tests/test_agent_08_risk_portfolio.py, tests/test_postgres_migrations.py

Observed class: RiskEvaluator

Constructor:
~~~python
RiskEvaluator(
    *,
    policy: RiskPolicy,
    demo_config: DemoOnlyConfig,
)
~~~

Evaluation entry point:
~~~python
evaluate(
    proposal: TradeDecision,
    *,
    account: RiskAccountState,
    contract: BrokerContractSpec,
    quote: MarketQuote,
    now_utc: datetime,
) -> RiskAssessment
~~~

Observed helper:
~~~python
proposal_sha256(proposal: TradeDecision) -> str
~~~

Observed class: RiskApprovalTokenService

Issue:
~~~python
issue(
    session: Session,
    proposal: TradeDecision,
    assessment: RiskAssessment,
    account: AccountSnapshot,
    *,
    now_utc: datetime,
    demo_config: DemoOnlyConfig,
    ttl_seconds: int = 30,
) -> str
~~~

Consume:
~~~python
consume(
    session: Session,
    raw_token: str,
    proposal: TradeDecision,
    account: AccountSnapshot,
    *,
    now_utc: datetime,
) -> ConsumedRiskApproval
~~~

Risk evaluation is deterministic and independent of LLM output. Approval is single-use, time-bounded and bound to proposal/account identity. Preserve Decimal arithmetic, broker metadata checks, stale-state rejection and concurrency safety.

---

## 10. Agent 09 — Research and Learning

**Primary source:** app/agents/agent_09_research_learning/service.py  
**Other modules:** factory.py and generator.py  
**Main tests:** tests/test_agent_09_candidate_generator.py, tests/test_agent_09_research_learning.py

Observed lifecycle enum: ResearchStatus
- INVESTIGATING
- CANDIDATE
- VALIDATED
- REJECTED
- DEPRECATED

Observed service: ResearchArtifactService

Entry points:
~~~python
create_investigation(
    session: Session,
    *,
    version_key: str,
    artifact_kind: str,
    spec: ResearchCandidateSpec,
    now_utc: datetime,
    parent_version_key: str | None = None,
) -> ResearchArtifact
~~~

~~~python
transition(
    session: Session,
    *,
    version_key: str,
    target: ResearchStatus,
    now_utc: datetime,
    reason: str,
) -> ResearchArtifact
~~~

~~~python
record_validation(
    session: Session,
    *,
    version_key: str,
    evaluation_run_key: str,
    now_utc: datetime,
    human_approval_required: bool = True,
) -> ResearchArtifact
~~~

~~~python
record_human_promotion_approval(
    session: Session,
    *,
    version_key: str,
    human_actor: str,
    now_utc: datetime,
    approval_reference: str,
) -> None
~~~

The service verifies artifact hashes and lifecycle transitions. A candidate is not an active strategy. Agent 09 must not mutate active aliases/configuration; Agent 10 evaluation and human approval remain mandatory.

---

## 11. Agent 10 — Walk-Forward Evaluation

**Primary source:** app/agents/agent_10_testing_evaluation/walk_forward.py  
**Simulation:** app/agents/agent_10_testing_evaluation/simulation.py  
**Main tests:** tests/test_agent_10_walk_forward.py, tests/test_agent_10_simulation.py

Observed protocol constant: walk-forward-sequential-v2.

Observed class: WalkForwardEvaluator

Constructor:
~~~python
WalkForwardEvaluator(session_factory: sessionmaker[Session])
~~~

Run entry point:
~~~python
run(
    *,
    run_key: str,
    snapshot_id: int,
    observations: Sequence[BarObservation],
    predictor: Predictor,
    scorer: Scorer,
    as_of_start_index: int,
    final_holdout_bars: int,
    seed: int,
    candidate_version_key: str | None = None,
    minimum_observations: int = 2,
    run_metadata: Mapping[str, Any] | None = None,
) -> WalkForwardResult
~~~

The evaluator must freeze agent outputs before outcome reveal, preserve immutable dataset snapshot identity, keep final holdout sealed and record deterministic run metadata. Read simulation.py for exact fill/cost assumptions and supported order behavior; do not infer them from generic backtesting requirements.

---

## 12. Master Supervisor

**Primary source:** app/agent_workspace/supervisor.py  
**Related:** reviews.py, web_research.py, server.py, agui.py  
**Main tests:** tests/test_master_supervisor.py, tests/test_supervisor_structured_reviews.py, tests/test_agui_workspace.py

Observed class: MasterSupervisorService

Constructor accepts:
- session_factory: sessionmaker[Session]
- provider: JsonAnalysisProvider
- model_version: str
- optional web_research_provider: WebResearchProvider

Observed entry points:
~~~python
research_web(
    query: str,
    *,
    now_utc: datetime,
    max_results: int = 5,
) -> tuple[ResearchEvidence, ...]
~~~

~~~python
research_and_summarize(
    query: str,
    *,
    now_utc: datetime,
    max_results: int = 5,
) -> dict[str, Any]
~~~

~~~python
review_stage(
    session: Session,
    *,
    stage: SupervisorReviewStage,
    decision_snapshot_hash: str,
    context: Mapping[str, Any],
    evidence_refs: Sequence[str],
    now_utc: datetime,
    outcome_snapshot_hash: str | None = None,
    parent_review_content_hash: str | None = None,
) -> int
~~~

~~~python
async respond(message: str, *, thread_id: str) -> str
~~~

The supervisor is advisory only. Review stages and persisted evidence do not confer execution/risk authority. Keep permission boundaries explicit and test that the supervisor cannot call order/risk mutation pathways.

---

## 13. Persisted orchestration state machine

**Source:** app/orchestration/state_machine.py  
**Main tests:** tests/test_state_machine.py, tests/test_checkpoint_persistence.py

Observed types:
- Checkpoint
- CheckpointStore protocol
- InMemoryCheckpointStore
- CycleStateMachine
- InvalidTransition
- CheckpointConflict

Observed state machine methods:
~~~python
start(correlation_id: str) -> Checkpoint
~~~

~~~python
transition(
    current: Checkpoint,
    target: CycleState,
    event: CheckpointEvent,
    *,
    expected_version: int | None = None,
    reason: str | None = None,
) -> Checkpoint
~~~

The persistent store uses version checks to prevent conflicting checkpoint writes. Do not retry an uncertain external side effect solely by replaying a state transition; reconcile the external system first.

---

## 14. Change control for public interfaces

Before changing any entry point above:

1. Search every caller and test in the current repository.
2. Determine whether the contract is persisted, serialized, cached or consumed by another agent.
3. If persisted/serialized, version the schema and define compatibility/reanalysis behavior.
4. Add success, invalid-input, stale-input, timeout, replay and failure-path tests as applicable.
5. Update the focused specification, this reference and PROJECT_COMPLETION_CHECKLIST.md.
6. Run unit and PostgreSQL integration tests, Ruff, formatting, strict mypy and all CI jobs.
7. Record the commit and evidence. Do not claim target acceptance from mocks.

This document records only signatures visible at its source-inspection baseline. Re-fetch the actual file before copying a signature into a new implementation.
