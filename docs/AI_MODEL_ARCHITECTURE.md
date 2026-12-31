# AI Model Architecture and Agent Mapping

**Repository:** `DeadBotKing/AI_Trading_System`  
**Canonical branch:** `main`  
**Document status:** Architecture baseline — candidate models are not production-approved  
**Last reconciled:** 2026-12-31  
**Scope:** Model responsibilities, agent mapping, local runtime policy, candidate inventory and acceptance gates for v1.

---

## 1. Purpose and binding principles

This document defines which workloads require machine-learning models, which require language models, and which must remain deterministic. It prevents unnecessary model downloads and prevents an LLM from becoming an implicit trading or risk authority.

Binding principles:

1. Ten logical agents do **not** require ten model instances. Agents use a shared local inference service where semantic language work is justified.
2. No LLM is required for numeric indicators, position sizing, portfolio limits, order validation, accounting, execution or backtest scoring.
3. Agent 6's trading decision is deterministic and policy-driven. LLM output may explain or summarize evidence but cannot override the deterministic result.
4. Agent 8 is the independent deterministic risk authority. Agent 7 is the only order submitter.
5. Agent 5 starts with reproducible statistical and tree-based baselines. Neural forecasting candidates must beat those baselines out of sample before promotion.
6. CPU-only inference is the required baseline. GPU acceleration is optional and must be measured on the target PC.
7. The application uses its repository-owned provider interface. The selected v1 application integration remains Unsloth Desktop/Studio through its OpenAI-compatible local API. llama.cpp may be used for isolated GGUF experiments and benchmarks; that does not silently replace the application runtime decision.
8. Model downloads, successful loading, syntactically valid JSON and model-reported confidence are not evidence of financial accuracy.
9. No cloud LLM fallback is allowed in the v1 trading decision path.
10. All v1 trading and execution remains demo-account-only.

## 2. Minimum model stack

The minimum viable stack is **one shared local language model plus a forecasting stack that begins with non-neural baselines**.

| Capability | v1 choice | Dedicated model required? | Status |
|---|---|---:|---|
| News interpretation and semantic extraction | One shared local LLM, with Gemma 3 4B as the current candidate | Yes, for semantic language tasks | Candidate runs locally; quality acceptance open |
| Research summarization and operator explanations | Reuse the same shared local LLM | No additional model | Candidate workload; acceptance open |
| Technical indicators and market structure | Deterministic Python implementation | No | Existing Agent 2 implementation; retain deterministic |
| Trading decision and abstention | Deterministic rules/policy over validated evidence | No | Do not delegate authority to an LLM |
| Portfolio/risk calculations | Deterministic Python | No | Mandatory independent control |
| Price forecasting | Naive/statistical baselines first; LightGBM candidate; Chronos-3 Small experimental candidate | Not initially | Forecast quality and promotion gates open |
| Embeddings / semantic retrieval | Defer until a measured retrieval need exists | No, not in initial stack | Not required for v1 baseline |
| Vision/chart-image model | Out of initial scope | No | Structured OHLC/features are preferred |

Do not install a separate model for every agent. Do not run multiple large language models concurrently by default. A single resident model should serve bounded, prioritized requests with per-agent prompt/context isolation.

## 3. Ten-agent model allocation

| Agent | Responsibility | Model / computation | Permitted model role |
|---|---|---|---|
| 01 — Market Data Collector | MT5 quotes, bars, metadata and feed quality | Python + MT5 | None |
| 02 — Quantitative Market Analyst | Indicators, structure, volatility and regime features | Deterministic Python | None in the critical calculation path |
| 03 — Global News Collector | Approved-source news ingestion, deduplication and timestamps | Python + approved feeds | None |
| 04 — News Intelligence Analyst | Article evidence extraction, event classification, relevance and uncertainty | Shared local LLM candidate + deterministic schema/evidence validation | Semantic extraction only; never a standalone trade signal |
| 05 — Price Forecasting Engine | Statistical/ML forecasts and uncertainty | Naive/random-walk/statistical baselines; LightGBM candidate; Chronos-3 experimental candidate | Forecast generation subject to walk-forward evaluation |
| 06 — Trading Decision Engine | BUY/SELL/HOLD/NO_TRADE proposal and abstention | Deterministic decision policy over Agents 1–5 outputs | LLM may provide a non-authoritative explanation only |
| 07 — Execution Engine | Validate and submit approved demo orders | Python + MT5 | None; model cannot submit or modify orders |
| 08 — Portfolio & Risk Manager | Sizing, exposure, drawdown, approval token and kill controls | Deterministic Python | None; never trust model-generated sizing |
| 09 — Research & Continuous Learning | Research, summarize evidence, propose candidate improvements | Shared local LLM + deterministic experiment tooling | Research assistance; no direct active-strategy mutation |
| 10 — Testing & Evaluation | Leakage-free replay, metrics, cost model and candidate evaluation | Python/statistics/ML evaluation libraries | No LLM required for scoring; optional report narration only |

### 3.1 Master Supervisor

The Master Supervisor is a cross-cutting supervisory service, not Agent 11. It may reuse the shared local LLM to summarize frozen evidence and draft advisory reviews. It has read-only access to decision/evaluation evidence and cannot change active models, strategies, risk settings or execution state.

## 4. Language-model decision

### 4.1 Current primary candidate: Gemma 3 4B Market Analyst

Operator-reported local artifact and test facts:

- Fine-tuned/merged Gemma 3 4B instruction model, based on `google/gemma-3-4b-it`.
- Local Hugging Face model directory: `E:\AISoftware\gemma3-4b-market-analyst-merged`.
- Original safetensors file was inspected as BF16; its recorded SHA-256 is `02CBE2BFBBD62571F924C2C8FBD4B9A73A69ACFE702DEDF34362F5E827B8C06A`.
- A BF16 GGUF was exported to `E:\AISoftware\gemma3-4b-market-analyst-bf16.gguf`.
- The exported GGUF loaded and generated a response using the CPU-only llama.cpp CLI on the target PC.
- One controlled EURUSD example exposed a basic numeric-comparison error: the model incorrectly described 1.0850 as below EMA 1.0820. This is a material quality defect, not a runtime failure.

Disposition:

- Keep the original Hugging Face model unchanged.
- Keep BF16 as the current reference artifact.
- Do not promote Gemma to production Agent 4 until it passes the evaluation suite in Section 7.
- Do not treat the model card/README benchmark claims as independently verified project evidence.
- Q4_K_M may be created later as a resource/latency candidate. It is not expected to improve reasoning accuracy and must be compared against BF16 on identical tests.
- The llama.cpp CLI test proves local loading and inference only. It does not prove integration with the application's selected Unsloth provider adapter.

### 4.2 Challenger candidate: Qwen family

- Qwen-family models are candidates, not a binding architecture requirement.
- The previously tested Qwen2.5-Coder-14B Q4_K_M is coding-oriented and was measured at approximately 2.69 generated tokens/second in one short CPU test, with high RAM use. It is not accepted as the default financial-news model.
- Qwen3.5 4B is an unvalidated candidate in this record. Do not download or integrate it until a concrete benchmark gap justifies the test and the exact artifact, license, runtime compatibility and resource budget are verified.
- Compare a challenger with Gemma using the same frozen prompts, data, schemas, scoring rubric and hardware measurements.

### 4.3 One shared LLM, not separate models per agent

Agent 4, Agent 9 and the Master Supervisor may call the shared local inference provider. Agent-specific prompts, context, schemas, permissions, request IDs and audit records must remain isolated. Use bounded queues, request timeouts, response-size limits and measured concurrency. Model unavailability or invalid output must produce an explicit unavailable/abstain state where the analysis is required.

## 5. Forecasting model decision

Agent 5 must not begin with a large neural model as its default.

### 5.1 Required baselines

Implement and preserve comparable baselines:

1. Naive random-walk / last-close forecast.
2. Historical log-return drift baseline.
3. Volatility-based prediction intervals.
4. LightGBM candidate using point-in-time features, only if it improves out-of-sample results.

All baselines and candidates must use the same instrument, timeframe, horizon, data snapshot and walk-forward split.

### 5.2 Chronos-3 Small candidate

The operator has reported downloading and successfully loading Chronos-3 Small in an isolated CPU environment, with an initial output tensor shape of `(1, 103, 6)`. This is an initial runtime check only.

Before adoption, verify and record:
- Exact upstream model identifier, license and artifact hashes.
- Input/output adapter and quantile interpretation.
- Startup time, inference latency, peak RAM and repeatability.
- Forecast quality against naive/statistical baselines.
- Performance by instrument, timeframe, horizon and market regime.
- Chronological walk-forward results and an untouched final holdout.

Chronos is an Agent 5 time-series candidate. It is not a news-analysis LLM and must not be used as one.

## 6. Target-machine resource policy

Known development PC profile:

- CPU: Intel Core i7-10700K, 8 physical cores / 16 logical processors.
- RAM: 32 GB.
- GPU: NVIDIA GTX 1050 Ti, 4 GB VRAM.
- The tested llama.cpp CPU path is available. Earlier CUDA offload attempts with another runtime/build encountered a compatibility/toolchain error; GPU compatibility must be tested per runtime rather than assumed.

Operating policy:

1. CPU-only inference is the acceptance baseline.
2. GPU acceleration is optional and must be independently benchmarked with the exact runtime/build.
3. Do not keep multiple large LLMs resident without a measured need and a safe memory budget.
4. Record model load time, peak process/system RAM, tokens/second, request latency, context length and concurrency.
5. A low-memory or unavailable-model state must not disable deterministic data collection, indicators, risk checks or backtesting.
6. Do not install ML packages into the main project virtual environment merely to convert or inspect a model. Use isolated environments for model tooling where practical.
7. Do not add a new model download unless an evaluation result identifies a specific unmet requirement.

## 7. Model acceptance gates

A candidate is not accepted because it loads, responds fluently or returns valid JSON.

### 7.1 Shared LLM quality tests

Use a frozen, independently reviewed dataset and deterministic scoring where possible.

| Test area | Required checks |
|---|---|
| Numeric fidelity | Correct comparisons, units, signs, percentage/basis-point arithmetic and price-level ordering |
| Evidence grounding | Every factual claim traceable to supplied article/data spans; no invented facts or citations |
| Event classification | Correct event category, affected entities/instruments and event timing |
| Causal reasoning | Distinguish observed facts, plausible mechanisms and unsupported speculation |
| Contradiction handling | Detect conflicting indicators, sources and assumptions; do not silently choose one |
| Missing/stale data | Explicit uncertainty or abstention; never fabricate missing values |
| Instrument mapping | Correct canonical symbol and broker alias mapping from supplied registry |
| Structured output | Strict schema validation, enum validation, bounded strings and deterministic rejection of malformed output |
| Persian/English | Equivalent scenarios should retain equivalent labels and reasoning; test a broad paired corpus |
| Repeatability | Measure repeated runs with fixed model, prompt, seed/settings and inputs |
| Runtime | Latency, RAM, throughput, context limits, restart and failure recovery |

Self-reported confidence is not a calibrated probability. Calibration must be evaluated separately on an independently labelled sample.

### 7.2 Forecasting acceptance

- Use chronological walk-forward evaluation and preserve a sealed final holdout.
- Freeze predictions before revealing target outcomes.
- Prevent look-ahead leakage in feature availability and data revisions.
- Compare MAE/RMSE and directional accuracy against naive baselines.
- Evaluate quantile/interval coverage and calibration; report sample counts.
- Include transaction costs only for trading-strategy evaluation, not as a substitute for forecast error measurement.
- Report by instrument, timeframe, horizon and market regime.
- Do not promote on one profitable backtest or one aggregate score.

### 7.3 Promotion and rollback

Each model version must record:
- Upstream model ID and exact revision.
- Artifact SHA-256 and quantization.
- Runtime and runtime version/build.
- Prompt and schema versions.
- Hardware profile and inference settings.
- Frozen dataset version, test results and acceptance decision.
- Known limitations and rollback target.

Agent 9 may propose a candidate. Agent 10 evaluates it independently. Promotion requires explicit operator approval and a rollback path. No automatic self-modification.

## 8. Download / installation policy

### Already present or tested (operator-reported)

| Artifact | Current evidence | Next action |
|---|---|---|
| Gemma 3 4B Market Analyst HF BF16 | Local files inspected; original hash recorded | Preserve; complete quality tests |
| Gemma BF16 GGUF | Converted and CPU CLI inference succeeded | Use as reference candidate; no production promotion |
| Chronos-3 Small | Downloaded and initial isolated CPU load/inference reported | Verify provenance and evaluate forecasts |
| Qwen2.5-Coder-14B Q4_K_M | CPU inference tested; slow and RAM-heavy | Keep as historical benchmark only; do not use as default Agent 4 |

### Not approved for download/integration

- Qwen3.5 4B or any other new LLM: only after a documented benchmark gap.
- Separate LLMs for Agent 6, Agent 8, Agent 10 or Agent 7: not required.
- Embedding model: defer until retrieval evaluation demonstrates a need.
- Vision model: out of initial v1 scope.
- Fine-tuning another model: out of initial scope until a reviewed, licensed dataset and a demonstrated prompting/model gap exist.

## 9. Implementation sequence

1. Reconcile the existing shared local provider with the application runtime decision and current Agent 4/5/6 code.
2. Establish the Gemma BF16 reference evaluation suite, starting with numeric fidelity and evidence grounding.
3. Benchmark Gemma quantization variants only after the BF16 quality baseline is frozen.
4. Verify Chronos artifact provenance and adapter; run walk-forward comparison against existing Agent 5 baselines.
5. Evaluate LightGBM only where the existing feature pipeline and dataset support it.
6. Compare a Qwen challenger only if Gemma fails a defined quality or performance gate.
7. Record accepted model aliases and exact digests in the model registry/configuration; preserve rollback.
8. Keep Agent 7 activation blocked until the complete upstream safety, risk and evaluation gates are passed and the operator explicitly authorizes demo execution.

## 10. Current decision summary

**Approved architecture direction:** one shared local LLM provider for semantic language tasks; deterministic Python for all safety-critical and numeric decision work; a baseline-first forecasting stack for Agent 5.

**Current candidates, not production approvals:** Gemma 3 4B Market Analyst for Agent 4/9/supervisor semantic tasks; Chronos-3 Small for Agent 5 forecasting experiments; Qwen-family model only as a challenger if justified by benchmark evidence.

**No additional model download is currently required.** The next work is evaluation and integration reconciliation, not collecting more models.

**Safety:** v1 remains demo-only. LLM output cannot authorize risk, size a position, create an executable order or bypass Agents 7/8 controls.
