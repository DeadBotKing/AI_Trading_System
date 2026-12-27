# Local AI Infrastructure

## 1. Principle

All LLM inference used by the application must run locally on the Windows 11 host. Internet access is permitted for approved market/news sources and model downloads, but trading decisions must not depend on a paid or cloud LLM provider. The required v1 path is a locally hosted model served by Unsloth Desktop/Studio through its OpenAI-compatible API. The application must remain runtime-neutral behind its own provider interface; Ollama is not a required or assumed dependency.

## 2. Model-serving abstraction

Implement a provider interface independent of any model runtime. The initial adapter targets Unsloth's OpenAI-compatible local API, with configurable base URL, model identifier, timeout and a strict maximum response-body size. The application must check endpoint/model availability, model identifier/version where exposed, context limits where exposed, response latency and health. Use structured JSON outputs validated against Pydantic schemas. Invalid output is rejected and must never reach execution. Do not add an Ollama dependency or provider configuration.

## 3. Model allocation

Do not hard-code a model size before hardware discovery. On first setup, detect:
- CPU model and logical cores.
- Total and available RAM.
- GPU model, VRAM and supported acceleration backend.
- Free disk space.
- OS architecture and Python compatibility.

Then recommend a model profile based on measured resources. Keep a small local model option for extraction/classification and allow deterministic non-LLM code for all numeric/risk-critical tasks. The app must remain usable in a no-LLM degraded mode for data collection, quantitative indicators, risk controls and backtesting.

Qwen-family models may be evaluated as candidates, not mandated. Benchmark latency, structured-output reliability, Persian/English news handling, resource use and repeatability on the target PC before selecting a default.

## 4. Workload separation

- LLM: news interpretation, research summarization, explanation and operator assistance.
- Deterministic Python: indicators, feature engineering, risk sizing, validation, order construction and accounting.
- ML forecasting: baseline/statistical models and tree-based models such as LightGBM; evaluate before adopting heavier neural networks.

Never ask an LLM to calculate final position size or authorize its own order.

## 5. Model lifecycle

Store model name, exact version/digest, quantization, runtime, prompt/schema version, evaluation results and artifact hash. A model update creates a new immutable version and must pass regression tests. Rollback must be supported.

Unsloth is the selected local model runtime and supports both inference and fine-tuning workflows. Fine-tuning remains out of initial scope: first establish a reproducible inference baseline and evaluation set. Consider Unsloth LoRA/QLoRA fine-tuning only after collecting a clean, licensed, reviewed dataset and demonstrating that prompting or smaller task-specific models are insufficient. Fine-tuned candidates must pass Agent 10 evaluation and operator approval before use.

## 6. Resource controls

Support configurable CPU/GPU use, context length, concurrency, request timeout and memory budget. Avoid running multiple large models concurrently on unknown hardware. Provide a startup diagnostic and a clear warning if the selected model exceeds available resources.

## 7. Failure behaviour

If the local model is unavailable or returns malformed/low-confidence output, mark the relevant analysis unavailable. The decision engine should abstain when that analysis is required by strategy policy. No cloud fallback without explicit future approval.

## 8. Operator-approved CPU-first, GPU-optional profile (D5)

- CPU-only inference with system RAM is the required v1 baseline and must be usable/tested without a GPU.
- GPU acceleration is optional. Detect the exact device, dedicated VRAM and supported runtime backend; do not infer compatibility from vendor presence alone.
- Keep agent/business logic independent of CUDA, GPU vendors and GPU-only libraries. Accelerator selection belongs to configuration/runtime/provider infrastructure.
- If GPU initialization or allocation fails, fall back to CPU when the selected runtime supports safe fallback; otherwise report a clear unavailable state. Deterministic risk checks, order validation and execution safety must remain independent of inference placement.
- Benchmark the CPU baseline first. Compare optional GPU execution with the same model, quantization, context, prompts and workload. Do not promise throughput or lock a final model before repeatable target-machine benchmarks.

## 9. Shared local inference for independent agents (D9)

All ten agents remain separate logical specialists with their own responsibilities, state, permissions, inputs/outputs and audit trail. They submit semantic tasks to a shared local model-serving/provider layer rather than loading ten independent model instances by default. Reuse a loaded model where supported; apply bounded queues, request priorities, timeouts, per-agent context/prompt boundaries and concurrency limits based on measured CPU/RAM. Orchestration does not imply all agents run simultaneously. Shared inference never grants shared authority: only Agent 7 submits MT5 orders, and deterministic Agent 8 approval remains mandatory.
## 10. Unsloth and OpenBot integration decision

- Unsloth Desktop/Studio is the local model runtime and model-management surface. The Python application talks to its local OpenAI-compatible API through an adapter; it does not embed or import Unsloth internals into agent business logic. Agent 4 is constructed through `build_news_intelligence_analyzer`, which reads `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_MODEL`, optional `LOCAL_LLM_API_KEY`, `LOCAL_LLM_TIMEOUT_SECONDS` and `LOCAL_LLM_MAX_RESPONSE_BYTES`. The factory validates required settings and permits loopback endpoints only. The HTTP adapter reads at most the configured response limit plus one byte, rejects oversized responses, and never parses an unbounded model response. Agent 4 converts model unavailability or invalid structured output into an explicit abstention; it does not trigger a cloud-provider fallback.
- OpenBot is the operator-facing agent workspace. Connect the existing Python agents to OpenBot through AG-UI endpoints/adapters while retaining their prompts, permissions, state machine, database contracts and execution controls in this repository.
- OpenBot is not the authoritative trading orchestrator. The persisted workflow state machine and deterministic risk/execution services in this repository remain authoritative. OpenBot approvals and UI interactions must not bypass Agent 8 risk approval or Agent 7's exclusive order-submission boundary.
- OpenBot's application template is MIT-licensed. Its Intelligence service has separate licensing/terms; the personal local desktop path has a free local license, while production/team self-hosting may require a paid license. The v1 requirement is personal local use only; do not assume every OpenBot deployment mode is free.
- Keep the core application usable if OpenBot is unavailable. OpenBot is a workspace integration, not a runtime dependency of market collection, backtesting, risk checks or MT5 demo safety.
- No paid model API, paid agent service, cloud inference fallback or paid OpenBot production service is required for v1. Any future exception requires explicit operator approval.


## 11. Agent 5 local scenario forecasting

- Agent 5 may request a structured scenario forecast from the configured local LLM through the shared provider adapter. Its output schema includes bullish, bearish and neutral probabilities, price targets/ranges, forecast horizon, confidence/uncertainty, assumptions, invalidation conditions, evidence and model version.
- The three scenario probabilities must validate to a total of 1.0. Instrument, timeframe and forecast timestamp must match the supplied market context. Price targets are validated against the latest observed close; malformed or mismatched outputs are rejected.
- Quantitative inputs, including the latest close and ATR-derived features, are supplied by the deterministic analysis layer. The LLM must not invent missing market data.
- A deterministic statistical benchmark is also available: naive random-walk price, historical log-return drift and Gaussian-approximation 80%/95% intervals. Its assumptions and lack of calibration are reported explicitly; it is a benchmark, not a probability guarantee.
- A forecast is an uncertain scenario estimate, not a guaranteed price prediction or a calibrated probability unless a separate calibration evaluation has established that property.
- Forecast failures and missing required features must be surfaced as unavailable. They must not silently become neutral forecasts or trigger a cloud fallback.

## 12. Agent 6 scenario-consensus gate

- Agent 6 first obtains the existing deterministic technical decision. Local scenario forecasts are an additional confirmation gate; they do not replace the deterministic decision.
- For directional BUY/SELL decisions, the current integration requires matching forecasts across M5, M15 and H1, matching instrument and timestamp context, and sufficient directional agreement. Missing forecasts, timeframe/context mismatches or material disagreement cause abstention (NO_TRADE) rather than an unconfirmed directional decision.
- The current directional probability-difference threshold is a policy parameter in code, not a statistically calibrated confidence level. Scenario probabilities are subjective model outputs until calibration is demonstrated on held-out data.
- Scenario consensus does not create entry price, stop loss, take profit, position size, risk approval or an order. Those remain separate responsibilities of deterministic risk and execution services.
- Non-directional deterministic decisions are preserved; scenario output cannot turn them into BUY or SELL.

## 13. Current implementation boundary

- Agent 5's local scenario forecaster and factory, Agent 6's scenario-consensus gate and the decision-report integration are implemented in the development branch. The report obtains local forecasts and applies the consensus gate before exposing a directional decision.
- The local decision-narrative explainer is wired into the decision report and receives both technical and LLM scenario evidence. It may explain the deterministic action but cannot change it or create execution fields.
- Agent 6's `build_trade_decision` creates expiring, non-executable trade proposals from a deterministic BUY/SELL result, a matching point-in-time feature set and a fresh quote. The initial price-level policy uses an ATR stop, a fixed reward/risk ratio and a spread/quote-freshness guard. It does not size positions, approve risk or submit orders.
- These components do not constitute a completed OpenBot/AG-UI integration. OpenBot remains a planned operator workspace connection; the repository's own workflow and safety controls remain authoritative.
- All current trading execution remains demo-only. No live-order capability is enabled by these forecasting or consensus components.