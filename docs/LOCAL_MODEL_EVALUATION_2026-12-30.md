# Local Model Evaluation Record — 2026-12-30

**Project:** AI Trading System  
**Phase:** 03 — Agents 01–04  
**Work package:** 03.4 — Agent 04 News Intelligence / local-model target validation  
**Branch:** `main`  
**Status:** Preliminary target-machine evaluation recorded; production acceptance remains open.

## 1. Scope and evidence boundary

This record captures operator-run tests against the local OpenAI-compatible inference endpoint on the Windows 11 development PC. The results are evidence about the tested model, prompts, quantization, runtime and machine on this date. They are not evidence of profitable trading, calibrated probabilities, general news-analysis quality, or end-to-end Agent 03 → Agent 04 acceptance.

The tested Qwen model is **Qwen2.5-Coder-14B Q4_K_M**, served under the alias `qwen14b-cpu` by the bundled llama.cpp server at `http://127.0.0.1:8890/v1`. The process was observed as `llama-server`, PID 12080. Inference was configured CPU-only (`-ngl 0`) with an 8-thread setting and 2,048 context tokens. The model is coding-focused; these macroeconomic tests do not establish that it is the best or final model for Agent 04.

The local API key is intentionally not recorded. The endpoint was loopback-only in the recorded test setup.

## 2. Target machine and runtime context

- Windows 11 desktop.
- Intel Core i7-10700K, 8 physical cores / 16 logical processors.
- 32 GB RAM.
- NVIDIA GeForce GTX 1050 Ti, 4 GB VRAM.
- CUDA offload previously failed in the bundled llama.cpp CUDA backend with an unsupported-PTX-toolchain error. The tested Qwen server therefore used CPU-only inference.
- The model server remained available on port 8890 during the tests.
- A separate Aya 8B server had previously been tested on port 8889; do not assume both models should be kept resident for normal operation.

## 3. Qwen analytical test results

All results below were operator-run with temperature 0 and structured JSON mode where specified.

| Test | Result | Observed outcome | Limitation |
|---|---|---|---|
| Basic API / model health | PASS | Health endpoint and model listing responded; simple generation succeeded. | Confirms serving, not analytical quality. |
| Initial Fed surprise scenario | PARTIAL | Produced USD/EURUSD/gold directional output. | Contradictory or unsupported causal explanations; confidence appeared overconfident. |
| Strict JSON and schema validation | PASS | Required top-level fields, types and allowed bias enums validated. | Schema validity does not prove economic correctness. |
| Three macro scenarios | PARTIAL | Recognized a priced-in jobs surprise as likely neutral; other explanations were incomplete. | Some reasoning about growth and real yields was speculative. |
| Relative-yield comparison | PARTIAL | Correctly identified that a wider US–Eurozone real-yield differential supports USD. | Confused the opportunity-cost mechanism in one explanation. |
| Gold opportunity-cost test | PARTIAL | Correctly explained higher US real yields can raise gold's opportunity cost in one scenario. | Failed to distinguish absolute/global yield movement from an unchanged bilateral differential in another scenario. |
| Equivalent absolute/relative yield consistency | PASS | Three equivalent formulations produced consistent USD-neutral and gold-bearish conclusions when both US and Eurozone real yields rose equally. | Controlled prompt explicitly supplied the economic assumptions; not a broad benchmark. |
| Uncertainty / abstention | PASS | All three underdetermined scenarios returned uncertain USD and gold biases, `should_abstain=true`, and confidence 0.0. | Self-reported confidence is not calibrated; abstention threshold needs independent validation. |
| Persian / English consistency | PASS | Equivalent English and Persian scenarios returned identical USD bullish, EURUSD bearish and XAUUSD bearish biases and the same mechanism. | One paired scenario only; no broad bilingual news corpus or alias-coverage test. |
| Short-response resource benchmark | MEASURED | 61 completion tokens in 22.66 s; 2.69 tokens/s. | One short request; not a throughput, concurrency or stability benchmark. |

### 3.1 Selected raw measurements

- Strict JSON test: 111.79 s; 215 prompt tokens; 268 completion tokens; schema passed.
- Equivalent-yield consistency test: 155.03 s; 452 prompt tokens; 337 completion tokens; consistency checks passed.
- Uncertainty/abstention test: 128.60 s; 521 prompt tokens; 285 completion tokens; all three scenarios abstained.
- Persian/English consistency test: 112.35 s; 497 prompt tokens; 237 completion tokens; all three directional outputs matched.
- Resource benchmark: 22.66 s; 71 prompt tokens; 61 completion tokens; 2.69 tokens/s.

The model's reported confidence values included 0.8–0.9 on simple, explicitly constrained scenarios. These values must be treated as **uncalibrated self-reports**, not probabilities of correctness. The abstention test's 0.0 values are likewise model outputs, not statistically calibrated estimates.

## 4. Resource benchmark

Measured on the Qwen `llama-server` process during one short request:

| Metric | Measurement |
|---|---:|
| Logical processors used for normalization | 16 |
| Average normalized process CPU usage | 48.7% |
| Process CPU time accumulated during request | 176.64 s |
| Peak process Working Set | 8.71 GB |
| Peak process Private Memory | 8.20 GB |
| System available RAM before | 5.10 GB |
| System available RAM after | 4.81 GB |
| Completion speed | 2.69 tokens/s |
| Wall-clock response time | 22.66 s |

CPU time is process CPU time accumulated across threads; it can exceed wall-clock duration. The normalized CPU percentage was calculated against 16 logical processors. Memory values are process peak samples observed by the PowerShell sampling loop, not a full system-wide peak trace.

**Operational assessment:** the model loads and responds on the target desktop, but the measured generation speed is too low for frequent or latency-sensitive market-news analysis. The low remaining system-available RAM also makes simultaneous residency of multiple large models and other workloads undesirable. No real-time suitability is established.

## 5. Agent 04 disposition

**Preliminary result: usable for controlled offline experimentation only; not accepted as a production-quality news intelligence model.**

What has been demonstrated:
- Local OpenAI-compatible serving and basic health.
- Structured output can pass the tested schema.
- Some macroeconomic causal reasoning and equivalent-scenario consistency.
- A conservative abstention response when key information is deliberately missing.
- Consistent output for one equivalent Persian/English scenario.
- Actual CPU/RAM/latency measurements on the target desktop.

What has not been demonstrated:
- Broad, independent financial-news reasoning quality across instruments, event types and regimes.
- Correct source-grounded evidence extraction from real Agent 03 articles.
- Canonical instrument-universe and broker-alias mapping across the supported universe.
- Statistically calibrated confidence, relevance, materiality or abstention thresholds.
- Robustness to adversarial, contradictory, stale, revised or low-quality source material.
- Sustained throughput, concurrency, long-context behavior, memory stability or unattended runtime recovery.
- Production source allowlist and provider terms approval.
- End-to-end Agent 03 → Agent 04 target-machine acceptance.

**Safety disposition:** Qwen output remains advisory and non-executable. It must not place orders, bypass Agent 06/08 controls, or be interpreted as a trade signal by itself. Provider failure, invalid output, missing evidence or insufficient information must continue to fail closed / abstain.

## 6. Chronos-3 Small — Agent 05 candidate status

The operator reports that **Amazon Chronos-3 Small has been downloaded** on 2026-12-30.

This is recorded as a download confirmation only. The local file path, file integrity, package/runtime compatibility, model loading, inference behavior, forecast schema integration, CPU/RAM/latency and chronological out-of-sample quality have **not** yet been verified in this repository record.

Chronos-3 Small is an Agent 05 time-series forecasting candidate, not a replacement for Agent 04's news-language analysis model. It must be evaluated against the existing naive/statistical baselines using the same point-in-time datasets, forecast horizons and leakage-free chronological protocol. Do not treat model download or successful loading as evidence of forecasting skill.

## 7. Next acceptance actions

1. Verify the Chronos-3 Small local artifact path, size and integrity; record the exact upstream model identifier and license/usage terms.
2. Load Chronos in an isolated CPU-first environment and measure startup, inference latency and peak RAM without disturbing the current Unsloth setup.
3. Inspect the existing Agent 05 forecast adapter and contracts before writing integration code; avoid duplicating existing forecast paths.
4. Evaluate Chronos against naive/random-walk and existing statistical baselines with chronological walk-forward splits, fixed horizons, transaction-independent forecast metrics and a sealed holdout.
5. Connect Agent 04 to real, approved Agent 03 article revisions and independently score evidence fidelity, event classification, instrument mapping, directional mechanism, uncertainty and abstention.
6. Establish confidence calibration and acceptance thresholds from a frozen, independently labelled evaluation set.
7. Re-run sustained runtime/concurrency and restart/recovery checks before considering target-runtime acceptance.

**Phase 03 remains PARTIAL. Phase 04 remains open. No live trading authorization or model promotion is implied by this record.**
