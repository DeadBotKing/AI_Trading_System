# Backtesting & Evaluation Protocol

## 1. Purpose

Agent 10 evaluates each agent and the complete pipeline using a reproducible, point-in-time walk-forward simulation. It must not simply replay the full historical dataset to agents.

## 2. Sequential reveal protocol

For a dataset of 1,000 days:
- At decision day 400, agents receive only data available through day 400.
- They produce and persist forecasts, decisions, confidence, proposed entry/SL/TP and timestamps.
- Agent 10 freezes the outputs (immutable record and hash).
- Only then may the next day's actual data be revealed to the scoring process.
- Score the forecast/decision and simulate eligible orders using the next period's data.
- Advance the as-of boundary and repeat.

The evaluator and broker simulator may access future outcomes for scoring, but the agents under evaluation must not. Enforce this separation through separate service interfaces and permissions, not merely prompt instructions.

## 3. Point-in-time constraints

- No future bars/ticks, news or revised records visible to agents.
- News visibility is governed by publication and ingestion timestamps.
- Indicators/features are calculated only from visible data.
- No random train/test split for time-series evaluation.
- Any scaler, imputer, feature selector or model fitting is trained only on the training window.
- Purge/embargo overlapping labels where required by the forecast horizon.
- Hyperparameter tuning cannot use the final holdout set.

## 4. Execution simulation

Simulate bid/ask spread, commission, slippage, swap/financing where applicable, contract size, tick value, sessions, order types, partial fills if supported, minimum/step/maximum volume, stop distance and margin. Use broker-specific historical cost data when available; otherwise clearly label assumptions and run sensitivity scenarios.

Do not assume a trade is executable if the starting capital cannot satisfy volume and margin constraints. Report rejected/non-executable opportunities separately.

## 5. Metrics

Forecasting:
- MAE, RMSE, directional accuracy.
- Prediction interval coverage and width.
- Probability calibration and Brier/log loss when probabilities are emitted.

Trading:
- Number of trades, wins/losses, gross profit/loss, costs, net P&L.
- Final equity and percentage return.
- Win rate, profit factor, average win/loss, expectancy and planned/realized reward-risk.
- Maximum drawdown, Sharpe ratio with frequency/risk-free assumptions stated.
- Exposure, turnover, time in market and rejected trade counts.

Segment all metrics by instrument, timeframe, strategy horizon and market regime.

## 6. Agent-level evaluation

Evaluate Agent 1 data quality; Agent 2 feature correctness; Agent 3 source/timestamp coverage; Agent 4 extraction/relevance quality; Agent 5 forecast quality/calibration; Agent 6 decision consistency and abstention; Agent 7 order correctness/reconciliation; Agent 8 risk-limit enforcement; Agent 9 research reproducibility and promotion discipline; Agent 10 protocol correctness and leakage controls.

## 7. Agent 9 improvement loop

Agent 10 creates an evidence-backed report and sends failure cases to Agent 9. Agent 9 may create a candidate strategy/model/configuration. Agent 10 reruns the candidate on development/validation windows using identical protocol and baselines. A human must approve promotion. Agent 9 cannot see or tune against the final holdout.

Do not change a model based on one losing trade. Require a predeclared minimum sample size and statistical/robustness checks appropriate to the method.

## 8. Financial report

For a user-selected initial balance (e.g. USD 100), report:
- Starting balance and currency.
- Trades attempted, executable, rejected, filled and closed.
- Winning/losing trades.
- Gross profit, gross loss, commission, swap, slippage and net P&L.
- Final balance and return.
- Win rate, profit factor, max drawdown, average win/loss and equity curve.
- Performance by instrument, timeframe, regime and horizon.
- Agent-specific faults and version-to-version comparison.

All reports must label data coverage, assumptions, cost-model fidelity and limitations. Never fabricate results or present illustrative numbers as measured results.

## 9. Repeatability

Store protocol version, code commit, random seed, dataset snapshot IDs, cost model, broker specifications, model/strategy versions and configuration hash for every run.

## 10. Historical coverage policy (D7)

The initial target is at least three years of historical market data per instrument/timeframe where the selected MT5 broker makes it available. This is a target, not a hard minimum that blocks all evaluation.

- During MT5 discovery, measure the maximum actually retrievable history for each instrument/timeframe and record start/end timestamps, usable duration, gaps, duplicates, timeframe coverage and quality limitations.
- If less than three years is available, use the maximum usable history retrieved from that MT5 broker. Clearly label the run as sample-constrained; never describe a two-year or shorter sample as meeting the three-year target.
- Do not fabricate, extrapolate or silently supplement missing history. Any external data source requires a separate proposal and approval covering licensing/terms, provenance, symbol mapping and feed reconciliation.
- If more than three years is available, preserve the measured availability and document the selected evaluation window/rationale. Maintain chronological walk-forward evaluation and an untouched final holdout within the available dataset; Agent 9 must not access the holdout during research/tuning.
- Every report must state actual coverage and material data-quality limitations alongside metrics.

## 11. Master Supervisor evaluation and ChatGPT-assisted analysis replay

The Master Supervisor must be evaluated as a component, not assumed correct. For every replay timestamp, freeze the evaluated agents' decision packet and the supervisor's pre-outcome review before revealing later market outcomes. A separate post-outcome scorer may then append the outcome assessment. Evaluate diagnostic precision/recall where labels are supportable, confidence calibration, evidence traceability, reproducibility, false-positive/negative rates, latency and out-of-sample impact of recommendations versus unchanged baselines.

The interim ChatGPT-assisted workflow should use the same replay discipline when records are available: persist exact input snapshot and analysis output before linking later market/trade outcomes. Record model identity and prompt/template version when available; unknown metadata must remain unknown. Do not assume ChatGPT model behavior is deterministic across sessions. Do not tune against the final holdout. No one losing trade is sufficient evidence to change a strategy or label an agent faulty. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).
