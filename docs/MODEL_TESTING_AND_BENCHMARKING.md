# Local model test and benchmark harness

## Purpose

Run repeatable llama.cpp checks for local model correctness, output-contract compliance and throughput. The harness does not alter model files, quantize weights, connect to a broker, or submit trades.

## Requirements

- Windows PowerShell 5.1 or PowerShell 7
- A local `llama-cli.exe`
- A local GGUF model
- The repository's `tests/model_quality/numeric_response.gbnf` grammar file
- No Python packages or network access required

## Run

From the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\model_benchmark.ps1" -RunsPerCase 3 -Threads 8
```

The execution-policy bypass applies only to this PowerShell process; it does not change the machine's persistent policy.

The harness uses greedy decoding (`--temp 0`) with a fixed seed (`42`) so repeated runs are more comparable. It also supplies `numeric_response.gbnf` through llama.cpp's grammar constraint. This forces the response into the required JSON shape and allowed labels; it does not determine which comparison or ordering is correct. Semantic correctness is still scored independently against the expected values. Keep CPU thread count, context, batch settings, model file and machine load identical between model comparisons. Each repetition launches a fresh llama.cpp process and therefore includes model loading. Wall time includes process startup and inference.

## Outputs and independent quality dimensions

The harness writes one raw text log per case and repetition, plus a timestamped CSV. It reports these dimensions independently:

- `json_valid`: the model response contains a parseable JSON object.
- `schema_valid`: all four required keys exist, no unexpected keys exist, comparison fields are strings, and `ordering_high_to_low` is an array.
- `comparisons_match`: all three comparison values match the expected result for the case.
- `ordering_match`: the ordered array matches the expected labels exactly.
- `raw_json_only`: the model response is only the JSON object, without Markdown fences or surrounding prose. The grammar constraint is intended to enforce this output contract.
- `full_pass`: process exit is zero and every dimension above passes.

The CSV also records per-run prompt throughput, generation throughput and wall time. A JSON parse pass is not a quality pass. Review the raw logs when a dimension fails.

Exit code 0 means every run passed all dimensions; exit code 2 means at least one run failed.

## Current test coverage

The starter regression set contains:
1. Descending price/EMA ordering.
2. Ascending price/EMA ordering.
3. Equality boundary with a deterministic tie-break rule.

For every `X_vs_Y` comparison field, the first named value is compared against the second: `above` means X > Y, `below` means X < Y, and `equal` means X = Y. This convention is stated explicitly in every prompt to avoid directional ambiguity.\n\nThese cases are intentionally small and deterministic. Greedy decoding and a fixed seed reduce sampling variability; the grammar isolates semantic reasoning from free-form formatting failures. They test arithmetic comparisons and label ordering only; they do not measure market forecasting, news understanding, trade selection or profitability.

## Architecture boundary

Numerical comparisons, sorting, schema validation, risk limits, trade decisions and MT5 execution must remain deterministic Python responsibilities. An LLM may explain or summarize validated inputs, but its numerical claims must not override deterministic calculations.

## Limitations

This is a starter regression set, not a complete financial reasoning benchmark. Do not use it to approve a model for trading. Record a BF16 baseline before testing quantized variants. A model passing these tests is not automatically approved for any trading task.

## English financial-news classification benchmark

Run the separate news-classification suite (it does not replace the numeric regression suite):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\news_benchmark.ps1" -RunsPerCase 2 -Threads 8
```

The expanded suite contains 30 controlled English news snippets: 13 EURUSD cases, 9 XAUUSD cases and 8 BTCUSD cases. Coverage includes central-bank policy, inflation surprises, institutional flows, real-yield and US-dollar drivers, regulatory developments, network events and explicitly unverified rumors. Start with `-RunsPerCase 1` for a faster 30-case screening run; use at least `-RunsPerCase 3` when comparing candidate models or confirming a result. The prompt now defines quote direction separately for EURUSD, XAUUSD and BTCUSD; maps the news domains to their intended v1 instruments; prohibits defaulting unrelated gold/Bitcoin news to EURUSD; and defines the event-category boundaries and confidence rubric. Directional bias is first-order pressure, not a trade recommendation. Expected labels remain a small, declared test key rather than universal financial truths, and indirect macro relationships remain conditional.

It scores two semantic dimensions independently:

- `classification_match`: exact agreement on event category, affected v1 instruments and evidence status and confidence.
- `market_impact_match`: exact agreement on `directional_bias`, interpreted as first-order directional pressure for the named instrument rather than a trade recommendation.
- `semantic_match`: both dimensions pass.

The CSV also records failed fields separately as `failed_classification_fields` and `failed_impact_fields`, and the console summary reports each dimension plus per-field classification failures. This prevents a directional-impact error from being confused with an event-classification error. Greedy decoding, a fixed seed and a GBNF output grammar constrain formatting; they do not guarantee factual understanding. The fixed expected labels are a narrow regression test, not universal financial truths. In particular, FX-pair direction is conditional on other drivers being unchanged, and a confirmed flow or reserve change does not establish future returns. Human review of raw logs and summary quality remains mandatory. A pass does not authorize trade decisions or model deployment.

The news benchmark is deliberately separate from numeric tests. Model-generated news interpretation is advisory only; Python remains authoritative for data validation, indicators, risk and execution. All prompts and test news are English.


## News benchmark rubric validation (v2)

The output contract has five fields. The former `mentions_unprovided_numbers` field was removed because the constrained response contains no free-text or numeric-value field, so a model self-report about invented numbers was not independently observable. See [NEWS_BENCHMARK_RUBRIC.md](NEWS_BENCHMARK_RUBRIC.md) for directional-pressure assumptions, event-category definitions and validity controls.

The prompt now explicitly distinguishes the sign of reported flows from certainty about future returns: a caveat that flows do not establish future returns must not erase the direction of the reported flow. It also specifies the first-order interpretation for policy, real-yield/USD proxies, network disruptions and regulatory approvals. The rubric remains conditional and is not a forecast. One run per case is screening only; use at least three repetitions and a separately authored holdout set before model approval.

### Independent news validation set

A separately authored 30-case holdout set is available at
`tests/model_quality/news_validation_tests.json` (10 EURUSD, 10 XAUUSD,
10 BTCUSD cases). It exercises additional policy guidance, inflation measures,
gold flows and macro proxies, Bitcoin on-chain/corporate flows, network and
exchange events, and unverified claims. It is intentionally separate from
`news_tests.json`; do not use the holdout set for prompt tuning or combine its
scores with the regression set.

Run the holdout set with the existing harness:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\\scripts\\news_benchmark.ps1" -CasesPath "tests\\model_quality\\news_validation_tests.json" -RunsPerCase 3 -Threads 8
```

The harness writes timestamped CSV and raw logs under
`reports\\model_benchmarks`. Preserve these outputs and inspect failed cases
before drawing conclusions. See `NEWS_BENCHMARK_RUBRIC.md` for the confidence
scale and label assumptions. Model approval requires both regression and
independent validation evidence; neither result authorizes autonomous trading.
