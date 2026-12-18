# Local AI Infrastructure

## 1. Principle

All LLM inference used by the application must run locally on the Windows 11 host. Internet access is permitted for approved market/news sources and model downloads, but trading decisions must not depend on a cloud LLM provider.

## 2. Model-serving abstraction

Implement a provider interface so Ollama is replaceable. The application must check model availability, model identifier/version, context limits, response latency and health. Use structured JSON outputs validated against Pydantic schemas. Invalid output is rejected and must never reach execution.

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

Fine-tuning is out of initial scope. Consider it only after collecting a clean, licensed, reviewed dataset and demonstrating that prompting or smaller task-specific models are insufficient.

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