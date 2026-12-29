# Ten-Agent Specifications

Each agent is a bounded component with typed inputs/outputs, deterministic error handling, versioned configuration and unit tests. LLMs may assist interpretation and research, but must not replace deterministic controls.

## Agent 1 — Market Data Collector

**Purpose:** Acquire and normalize broker market data for EURUSD, XAUUSD and BTCUSD.

**Responsibilities**
- Connect to the configured MT5 terminal and verify terminal/account state.
- Discover actual broker symbol names and contract metadata.
- Collect the latest tick/Bid/Ask, OHLC bars, spread and available volume fields. Capture session-window metadata only if the installed Python binding exposes an authoritative interface; otherwise record the limitation and keep gap candidates unclassified until an approved calendar is supplied.
- Support M1, M5, M15, M30, H1, H4, D1 and W1 where the broker provides them.
- Store source timestamp, receive timestamp, timezone normalization, quality flags and raw provenance.
- Detect gaps, duplicate/out-of-order records and stale feeds.

**Output:** normalized market observations, bar/tick records, instrument metadata and feed-health status.

**Must not:** create signals, choose trades or submit orders.

## Agent 2 — Quantitative Market Analyst

**Purpose:** Calculate technical/quantitative features and classify market regime.

**Features:** SMA/EMA, ADX, RSI, MACD, ATR, Bollinger Bands, realized volatility, swing highs/lows, support/resistance candidates, trend/range regime, breakout/fakeout candidates and market structure.

**Requirements:** explicit formulas, warm-up handling, NaN policy, timeframe alignment, feature version and as-of timestamp. No future bars.

**Agent 4 source handling:** the feed registry's provider, source kind and trust basis are passed as separate metadata to the local model, never appended to article evidence. Evidence spans are still validated only against the article text. The model-generated source-reliability score is replaced with a neutral 0.5 until historical calibration exists; `source_reliability_calibrated` remains false. Assessment reuse is invalidated when source metadata changes.

**Agent 3 feed ingestion:** a TOML registry supplies enabled official RSS feeds, each with HTTPS host allowlisting and a terms reference. The one-shot collector isolates source failures and continues collecting other feeds; it can be scheduled with Windows Task Scheduler. Forex Factory remains a manual-reference-only candidate and is never scraped or automatically ingested without a separately approved access method.

**Implemented quant-v5 baseline:** Wilder RSI/ATR/ADX with directional indicators; SMA/EMA/MACD and Bollinger/realized volatility; point-in-time Ichimoku cloud alignment; confirmed 2-left/2-right swing pivots; HH/HL and LH/LL market structure; breakout and fakeout candidates; and gap/irregular/stale-bar diagnostics. MACD and its signal line are calculated in a single linear pass; the visible Ichimoku cloud reads only the 52-bar source window ending 26 bars before the current bar. Current forming, unclassified and quality-flagged bars are rejected by the Agent 2 path. Gap candidates remain advisory because market-session calendars are not yet authoritative; stale or irregular data blocks local-LLM, deterministic directional and statistical forecasting. Feature outputs are persisted against hash-verified immutable source snapshots. This does not complete M4: Agents 1, 3 and 4 still require their own acceptance gates.

**Output:** feature vector, regime classification, levels and quality/confidence metadata.

**Must not:** send orders or claim indicator output is a calibrated probability.

## Agent 3 — Global News Collector

**Purpose:** Collect relevant economic, central-bank, geopolitical and instrument-related news from configured sources.

**Responsibilities:** source allowlist, API terms/rate limits, deduplication, language/source metadata, publication timestamp and ingestion timestamp, raw article reference/hash, corrections and late-arrival tracking.

**Must not:** invent article text, silently infer publication time, bypass paywalls or violate provider terms.

## Agent 4 — News Intelligence Analyst

**Purpose:** Assess news relevance and potential market impact.

**Output fields:** entities and ticker-safe instrument symbols, controlled event category, sentiment/direction, relevance, materiality, impact magnitude, confidence derived as 1 - uncertainty, expected horizon (immediate/intraday/short/medium/long/unknown), source reliability, freshness, uncertainty, evidence spans, schema version and model version. Relevance/materiality/confidence semantics are uncalibrated until historical calibration and acceptance thresholds are established. The provider receives only the semantic-output schema; article identity, model version, assessment timestamp and source-provenance fields are injected by the analyzer and are not requested from the model.

Use local LLM inference for semantic extraction if useful. Store the original article reference and timestamps. Distinguish factual extraction from inference. Do not turn sentiment into an order by itself.

## Agent 5 — Price Forecasting Engine

**Purpose:** Produce statistical/ML forecasts and uncertainty estimates.

**Initial models:** naive baselines, moving/volatility baselines, linear/statistical baselines and LightGBM. Add XGBoost or neural models only after measurable out-of-sample improvement.

**Implemented statistical baseline:** naive random-walk and historical log-return drift point forecasts with Gaussian-approximation 80%/95% intervals, minimum-history checks, closed-bar/as-of validation and explicit assumptions. This is not a calibrated forecast model. The local LLM scenario forecaster is an additional conditional scenario source. **Calibration reporting:** frozen scenario probabilities are evaluated with multiclass Brier score, log loss, top-label expected calibration error/reliability bins and class counts; the statistical point forecast is compared with the naive random-walk benchmark using MAE/RMSE and 80%/95% interval coverage. Reports mark small samples as insufficient and do not train or promote models. LightGBM training and automated walk-forward calibration orchestration remain outstanding.

**Output:** forecast horizon, point estimate or return estimate, prediction interval/quantiles, probability of direction only if calibrated, expected volatility, model version and training-data cutoff.

**Evaluation:** MAE/RMSE where appropriate, directional accuracy, calibration, interval coverage and performance by instrument/regime/horizon.

No model may train on the final holdout period.

## Agent 6 — Trading Decision Engine

**Purpose:** Convert validated analyses into a proposal or abstention.

**Allowed decisions:** BUY, SELL, HOLD, NO_TRADE.

**Proposal fields:** instrument, side, order type, entry constraints, stop loss, take profit, expiry, thesis, invalidation condition, forecast references, strategy version and evidence references.

NO_TRADE is a first-class and often correct outcome. Separate confidence scores from calibrated probabilities. Reject inconsistent or stale inputs.

**Must not:** size portfolio risk independently, bypass Agent 8 or submit orders.

## Agent 7 — Execution Engine

**Purpose:** Sole order-submission authority for the MT5 demo account.

**Responsibilities:** account verification, symbol mapping, fresh quote, spread/slippage guard, order_check, volume/step/min/max validation, tick-size/digits, stops/freeze levels, filling mode, session and margin checks, idempotency, order submission, reconciliation and error handling.

Require a valid, unexpired, single-use approval from Agent 8 tied to an exact order payload hash. Require protective SL in v1. Never blindly retry a timed-out submission; query broker state first.

**Hard restriction:** require a positively identified demo account and `trade_allowed=true` for approval consumption and order submission. A demo account with `trade_allowed=false` remains available to read-only ingestion, but Agent 8 must not issue an approval token and Agent 7 must not submit. Live trading must remain impossible in v1.

## Agent 8 — Portfolio & Risk Manager

**Purpose:** Independent deterministic pre-trade and ongoing portfolio risk gate.

**Responsibilities:** risk-to-stop calculation, volume sizing, portfolio and per-instrument exposure limits, daily loss, drawdown, concurrent positions, margin and emergency stop. Cross-instrument correlation/currency-group limits are not enabled until explicit broker-symbol group mappings are configured and tested.

Initial demo-only candidate parameters (not production recommendations; tune through testing):
- Risk per trade: 0.25% equity.
- Total open risk: 1.0% equity.
- Per-instrument open risk: 0.5% equity.
- Daily loss cap: 1.5%.
- Drawdown stop: 5%.
- Maximum concurrent positions: 5.
- Minimum planned reward/risk: 1.5.

These are configurable and must be tested. Risk calculations must account for contract size, tick value, currency conversion and broker rules. If required metadata is missing, reject. Daily opening equity must never be initialized silently from the current equity: the first-ever daily risk snapshot requires an explicit verified opening-equity seed and a non-empty source identifier, both audited and persisted for reuse after process restarts. If the seed or a recent persisted baseline is unavailable, Agent 8 blocks risk approval.

**Output:** APPROVE/REJECT, approved exact size, constraints, reason codes and one-time approval token.

## Agent 9 — Research & Continuous Learning

**Purpose:** Research, evaluate and propose controlled improvements.

**Responsibilities**
1. Research new trading, entry/exit, forecasting, news-analysis and portfolio methods.
2. Record source, assumptions, instrument/timeframe applicability and limitations.
3. Build reproducible experiments and compare with baselines.
4. Analyse every closed trade, including winners; a profitable outcome may still come from a poor decision.
5. Perform root-cause analysis across a statistically adequate sample; never modify a strategy because of one loss.
6. Route evidence-backed findings to the relevant agent owner.
7. Create candidate strategy/model/config versions and submit them to Agent 10.
8. Maintain a versioned knowledge base with statuses: INVESTIGATING, CANDIDATE, VALIDATED, REJECTED, DEPRECATED.

Knowledge records include method, source, assumptions, market/regime, timeframe, parameters, dataset version, test metrics, limitations, version and status. Every candidate carries an explicit UTC research cutoff. Source evidence and closed-trade reviews captured after that cutoff are rejected; the cutoff must not exceed the dataset snapshot's as-of time. Agent 10 requires the same cutoff to be at or before the first validation target, uses walk-forward protocol v2, freezes predictions before outcome reveal and reserves a non-empty final holdout. Agent 9 receives only pre-cutoff evidence/reviews and the snapshot identity, never the holdout observations.

**Restrictions:** no direct mutation of active strategy logic, model aliases, risk limits or execution settings. Promotion requires tests, explicit human approval and rollback capability.

## Agent 10 — Testing & Evaluation Agent

**Purpose:** Independent evaluator of individual agents and the integrated system.

**Walk-forward protocol:** for each evaluation step, the prediction timestamp is the target bar's event time (the target open). Only prior bars whose availability timestamp is at or before that time are exposed to the predictor; the target bar must still be unavailable. Agent 10 freezes and timestamps the prediction before revealing the target observation to the scorer. For candle-close replay, a prior bar becomes available at its nominal close plus the configured replay delay, so a delayed close is not incorrectly used to simulate an entry at the next candle's already-passed open. The evaluator records how many prior bars were excluded as unavailable. Reserve a final holdout that is not passed to either callback. Protocol v2 also requires Agent 5 scenario forecasts across M5/M15/H1 to target the same elapsed horizon (for example 12 M5 bars, 4 M15 bars and 1 H1 bar); the report CLI treats its horizon argument as M5 bars and converts it consistently.

Use point-in-time access for market and news data. Include realistic spread, commission, slippage, swap (where applicable), sessions, contract specifications, minimum volume and margin. If an example account balance (e.g. USD 100) cannot meet broker minimums/margin, report that the trade was not executable; do not fabricate a fill.

Evaluate agents separately and the full pipeline. Metrics include directional accuracy, forecast error, calibration, entry/exit quality, win rate, profit factor, net P&L after costs, maximum drawdown, Sharpe (with assumptions stated), average win/loss, reward/risk and equity curve.

Report by instrument, timeframe, market regime and strategy horizon (scalping/intraday/day/swing). Compare candidate versions against the same controlled baseline. Preserve an untouched final holdout set inaccessible to Agent 9.

After a test, send evidence-backed failure analysis to Agent 9 and request human authorization before repeating or promoting changes.

## Cross-agent runtime contract — shared local inference (D9)

The ten agents defined above are logically independent components. Each retains its own state, typed inputs/outputs, permissions, versioning and audit trail. Where semantic language-model work is required (principally Agents 4 and 9, and approved explanatory tasks), the agent calls the shared local model-serving/provider interface; it does not instantiate or own a separate model runtime. The serving layer may reuse a resident model and must enforce bounded queues, concurrency, request timeouts, priority and resource budgets. Agent-specific prompts/context must remain isolated and structured outputs must be schema-validated. Deterministic work remains in ordinary services. Shared model access does not grant order authority: Agent 7 alone submits MT5 orders and Agent 8's independent deterministic risk gate remains mandatory.

## Master Supervisor — cross-agent supervisory service (not Agent 11)

The Master Supervisor sits above Agents 1–10 and is not counted as an additional trading agent. It reviews frozen decision packets, issues advisory pre-outcome reviews, appends separate post-outcome assessments, identifies recurring fault patterns and routes evidence-backed recommendations to Agent 9. It evaluates its own diagnostic quality under Agent 10. The structured review service now supports linked `pre_trade`, `post_trade` and `self_evaluation` records, a typed fault taxonomy, evidence-reference allowlisting, teaching notes and human-gated recommendations. The loopback workspace exposes `/supervisor/research` and `/supervisor/research/brief`: free DuckDuckGo HTML search captures HTTPS result snippets and content hashes, and the local model produces an append-only, evidence-cited teaching brief. It does not fetch arbitrary result pages, mutate agent code/configuration or execute recommendations. Automated scheduling, direct Agent 9 candidate handoff and Agent 10 scoring of supervisor diagnostic quality remain outstanding. It has read-only access to decision/evaluation evidence and cannot submit orders, issue risk approval, change active agent configuration or promote candidates. Agent 8 remains the deterministic risk authority; Agent 7 remains the sole order submitter; Agent 9 proposes candidates; Agent 10 evaluates; operator approval is required for promotion.

## Interim external analyst — ChatGPT-assisted operator workflow

Before automated agents are complete, the operator supplies MT5 desktop snapshots/exports to ChatGPT and receives structured analysis, scenarios, invalidation levels, risk considerations and NO_TRADE where warranted. The operator verifies the current quote and manually places/manages demo orders. Store input snapshot, analysis output, timestamp, prompt/model identity where available, operator action and eventual outcome in canonical journal records. This is not a continuously running agent and does not imply direct MT5/localhost access. See [Master Supervisor & Interim Assisted-Trading Specification](MASTER_SUPERVISOR_AND_ASSISTED_MODE.md).
