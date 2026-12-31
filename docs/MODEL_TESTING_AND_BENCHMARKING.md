# Local model test and benchmark harness

## Purpose
Run repeatable llama.cpp checks for local model output correctness and throughput. The harness does not alter model files, quantize weights, connect to a broker, or submit trades.

## Requirements
- Windows PowerShell 5.1 or PowerShell 7
- A local llama-cli.exe
- A local GGUF model
- No Python packages or network access required

## Run
From the repository root:
```powershell
.\scripts\model_benchmark.ps1
```
Repeat each case three times for a more stable speed estimate:
```powershell
.\scripts\model_benchmark.ps1 -RunsPerCase 3 -Threads 8
```

The first run includes model load and warm-up effects. Keep CPU thread count, context, batch settings, model file and machine load identical between model comparisons.

## Outputs
- One raw text log per case and repetition
- One timestamped CSV with exit code, JSON validity, expected-field match, prompt throughput, generation throughput and wall time
- Exit code 0 means every run passed; exit code 2 means at least one run failed.

The JSON checker compares keys declared in each case's expected object. Review raw logs before interpreting a pass. Throughput is parsed from llama.cpp's final performance line; wall time is recorded independently.

## Limitations
The initial cases cover numerical ordering, inverse ordering and equality boundaries. This is a starter regression set, not a complete financial reasoning benchmark. Do not use it to approve a model for trading. Record BF16 baseline results before testing quantized variants.