# Master Supervisor & Interim Assisted-Trading Specification

**Status:** Approved product direction for documentation and architecture planning. Implementation remains subject to existing milestone authorization gates.
**Role:** Cross-cutting supervisory intelligence layer above Agents 1–10. It is not Agent 11 and has no trading or configuration authority.

## 1. Operating modes

### 1.1 Interim Operator-Assisted Analysis

Until the application is complete:
- MT5 desktop runs on the operator's Windows computer.
- The operator initiates each analysis and supplies a timestamped chart screenshot, CSV/OHLC export or quote snapshot to ChatGPT. Structured OHLC/tick data and Bid/Ask/spread are preferred; screenshots are supplementary and are not a precise feed.
- Inputs should identify broker, symbol, timeframe, timestamp/timezone and data source. Never provide broker passwords, API keys or unnecessary account identifiers.
- ChatGPT returns structured analysis: observed facts, assumptions, regime, technical levels, bullish/bearish/neutral scenarios, invalidation conditions, possible entry/SL/TP zones only when supported, risk considerations, uncertainty and explicit NO_TRADE when appropriate.
- The operator independently verifies the current quote and broker constraints, then manually submits and manages any demo order in MT5. ChatGPT does not click the MT5 UI or submit orders.
- After the horizon or trade closes, the operator supplies the result so the original analysis can be reviewed.
- This is user-triggered, not continuous background monitoring; direct access to localhost or the MT5 terminal is not assumed.

Use the same canonical decision/evidence/outcome schemas as the future agents. Journal the exact input snapshot, analysis timestamp, model/provider identity and prompt/template version when available, output, operator action and eventual outcome. Unknown metadata stays explicitly unknown.

### 1.2 Integrated Multi-Agent Mode

Agents 1–10 perform the automated market/news/forecast/decision/risk/execution/research/evaluation workflow. The Master Supervisor observes their versioned decision records, evaluates work before and after outcomes become available, and issues evidence-backed diagnostics and improvement recommendations.

## 2. Master Supervisor responsibilities

The Master Supervisor is a separate supervisory service/control plane above Agents 1–10:
1. Freeze and hash every decision packet before outcome reveal.
2. Review each agent decision using only information available at its decision timestamp.
3. Produce an advisory quality review after Agent 6 emits a proposal or NO_TRADE and before Agent 8's independent risk gate. It may flag concerns but cannot approve/reject risk or bypass any gate.
4. After the outcome becomes observable, append a separate post-outcome review comparing the frozen decision with market path, broker fills, costs and realized outcome.
5. Distinguish decision quality from outcome quality: a profitable trade can be poorly reasoned; a losing trade can be a valid decision under uncertainty.
6. Diagnose recurring faults across an adequate sample, segmented by agent, instrument, timeframe, version and market regime.
7. Attribute likely causes to data, features, news, forecast, decision, risk interface, execution, orchestration, evaluation or operations, with evidence, confidence and alternative explanations.
8. Send reproducible findings and candidate-improvement briefs to Agent 9.
9. Review Agent 9 experiment plans and Agent 10 evaluation evidence; recommend promotion, rejection, more testing or rollback.
10. Maintain a versioned supervisory knowledge base and audit trail.

## 3. Authority boundaries

The supervisor is advisory and diagnostic. It MUST NOT:
- Submit, modify, cancel or close an MT5 order.
- Issue Agent 8 risk tokens, authoritatively size a position, change risk limits or weaken protective-stop rules.
- Bypass Agent 7, Agent 8, demo-only guard, kill switch or orchestration state machine.
- Directly edit active prompts, models, strategies, feature logic, agent configuration or registry aliases.
- Automatically fine-tune the LLM from raw trading outcomes.
- Access the sealed final holdout for diagnosis/tuning.
- Label an agent faulty based on one trade or a small sample.

Agent 8 remains the deterministic risk authority; Agent 7 remains the sole order submitter; Agent 9 creates candidate changes only; Agent 10 independently evaluates them; the operator alone approves promotion of an exact candidate version/hash. Promotion requires reproducible tests and rollback capability.

## 4. Review protocol and anti-hindsight controls

### 4.1 Pre-outcome packet

Freeze/hash before future outcomes are revealed:
- decision/correlation IDs, UTC timestamp and as-of boundary;
- instrument, broker symbol, timeframe and session;
- market/news/feature snapshot IDs and availability timestamps;
- forecast, uncertainty/calibration metadata, proposal or NO_TRADE;
- agent, model, strategy, prompt and configuration versions/hashes;
- evidence references, warnings, freshness and quality flags;
- proposed entry/SL/TP/expiry, if any.

The pre-outcome review can access only this packet and point-in-time services bounded by its timestamp. Freeze/hash the review before outcome reveal.

### 4.2 Post-outcome assessment

A separate process receives the frozen packet plus eligible later evidence: market path over the declared horizon, order/deal/position lifecycle, fills/partials/rejections, spread, commission, swap, slippage, realized P&L, and stop/target/invalidation events. It appends an assessment linked to the original decision ID; it never rewrites the original packet or pre-outcome review.

### 4.3 Decision-quality rubric

Evaluate relevant dimensions separately: data integrity/freshness; feature correctness/regime; news relevance/source/timing; forecast error/calibration; decision consistency/abstention/invalidation; execution quality; risk-policy compliance; orchestration/reconciliation. Use baselines, sample counts, uncertainty intervals and regime segmentation. Do not invent universal thresholds before representative validation data exists. A single loss is not a failure label.

## 5. Fault taxonomy and recommendation lifecycle

Each finding records ID, linked decisions, affected agent/version, category, severity, evidence, as-of boundary, confidence, sample size, alternatives, reproduction steps and owner.

Categories: DATA_QUALITY, STALE_INPUT, FEATURE_OR_REGIME, NEWS_SOURCE_OR_INTERPRETATION, FORECAST_OR_CALIBRATION, DECISION_OR_ABSTENTION, RISK_CONTRACT, EXECUTION_OR_RECONCILIATION, ORCHESTRATION, EVALUATION_LEAKAGE, OPERATIONAL_CONFIGURATION.

Lifecycle:
`OBSERVED → INVESTIGATING → REPRODUCIBLE_FINDING → CANDIDATE_REQUESTED → UNDER_EVALUATION → VALIDATED / REJECTED / INCONCLUSIVE → HUMAN_APPROVED / HUMAN_DECLINED → PROMOTED_WITH_VERSION / ROLLED_BACK`.

Only Agent 9 authors candidate strategy/model/config artifacts. Agent 10 evaluates them under the approved protocol. The operator approves promotion. Preserve prior versions and rollback.

## 6. Evaluate the supervisor itself

Agent 10 measures diagnostic precision/recall where labels are supportable, false positives/negatives, confidence calibration, evidence traceability, replay reproducibility, latency/resource use, effect on cycle reliability and out-of-sample impact versus unchanged baselines. Plausible prose is not proof of a useful diagnosis. The supervisor must not grade itself using outcomes exposed to the agents under review.

## 7. Data model additions

Add append-only, versioned logical records:
- `decision_snapshots`: immutable pre-outcome packet, as-of time, source IDs, schema version and hash.
- `supervisor_reviews`: PRE_OUTCOME/POST_OUTCOME stage, supervisor/model/prompt version, input/output hashes and timestamp.
- `supervisor_findings`: taxonomy, severity, evidence, confidence, sample count, affected agent/version and linked decisions.
- `supervisor_recommendations`: experiment proposal, owner, expected effect, risks, status and provenance.
- `supervisor_candidate_evaluations`: candidate hash, baseline, dataset/fold IDs, metrics, holdout-access attestation and result.
- `manual_analyst_sessions`: operator-supplied snapshot, ChatGPT analysis, model identity (or unknown), prompt version and operator action.
- `manual_analyst_outcomes`: linked session, later market/trade outcome, costs and timestamps.
- `supervisor_approvals`: human approval/decline, timestamp, exact candidate hash and rollback reference.

All timestamps are UTC; prices/money/volume retain units and decimal-safe representation. Preserve provenance and revisions. Never store broker passwords or unnecessary personal/account identifiers.

## 8. Dashboard and connectivity

Add a Supervisor workspace showing separate pre/post reviews, agent scorecards with sample counts/uncertainty, recurring findings, evidence, Agent 9 recommendations, Agent 10 evaluations, approvals and rollback history. Add a Manual Analysis Journal linking supplied MT5 snapshots, ChatGPT output, operator action and later outcome. Filter by instrument, timeframe, agent, version, date and regime. Promotion is a separately authorized backend action bound to exact candidate hash.

MT5 desktop is the authoritative broker interface. The MT5 mobile app is not treated as a programmable data/execution API. A future authenticated read-only bridge may expose quotes, bars, metadata and history. Any ChatGPT connector/MCP adapter is separate; never expose localhost or MT5 directly to the public internet. Interim order execution stays manual. Future automated orders remain exclusively within Agent 7 and demo-only in v1.

## 9. Delivery sequence and authorization

- Interim manual analysis/journaling can begin immediately as an operator workflow; no application implementation is required to start.
- M0 remains repository foundation only and is the only milestone previously authorized for implementation.
- M3 establishes MT5 read-only connectivity and the canonical bridge/export path.
- M9 adds the Master Supervisor after decision, outcome, Agent 9 and Agent 10 evidence paths exist.
- Dashboard and Windows packaging follow as separate milestones.
- This document defines requirements; it does not authorize M1 or later implementation.

## 10. Non-goals

No guarantee of profitability; no autonomous self-modifying strategy; no live trading in v1; no direct ChatGPT-to-MT5 mobile integration; no unbounded background monitoring; no replacement of deterministic risk controls with an LLM.
