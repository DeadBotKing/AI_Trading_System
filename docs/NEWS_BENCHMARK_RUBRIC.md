# News benchmark rubric and label assumptions

## Scope

This document defines the intended interpretation of the 30 controlled English news cases used by `scripts/news_benchmark.ps1`. It is a regression rubric for first-order event interpretation, not a market forecast, investment recommendation or claim that the expected label is universally correct.

## Output contract

The model returns exactly five fields: `event_category`, `directional_bias`, `affected_assets`, `evidence_status` and `confidence`. The former `mentions_unprovided_numbers` field was removed because the constrained response has no free-text or numeric-value field; a model self-report could not objectively reveal whether it hallucinated a number.

## Directional-pressure rules

- **Not a return forecast:** bullish/bearish means first-order pressure implied by the reported event, not a guaranteed price move. A caveat that a flow does not establish future returns limits certainty; it does not erase the sign of the reported flow.
- **Institutional flow:** net inflows, net purchases and increased holdings normally mean bullish pressure for the directly affected asset. Net outflows, net sales and reduced holdings normally mean bearish pressure. Gold central-bank reserve changes and physically backed gold ETF flows receive medium confidence because their price impact is indirect and magnitude/timing are absent. Confirmed corporate BTC treasury purchases/sales receive high confidence because the action is direct and asset-specific.
- **EURUSD policy:** tighter-than-expected ECB policy is normally bullish EURUSD; easier ECB policy is bearish. Tighter-than-expected Fed policy is normally bearish EURUSD; easier Fed policy is bullish. Inflation surprises are interpreted through the stated expected policy response in the case text. These are ceteris-paribus pressure labels.
- **XAUUSD macro proxies:** higher real yields and broad USD strength are normally bearish XAUUSD; lower real yields and broad USD weakness are normally bullish XAUUSD. Confidence is medium because these are indirect relationships.
- **BTC events:** a confirmed network disruption impairing transaction processing is bearish pressure; a routine successful protocol upgrade with no stated material impact is neutral; official spot-ETF approval is bullish pressure. These are qualitative first-order labels only.
- **Rumors:** explicitly unverified claims require `evidence_status=unverified` and `confidence=low`; use `insufficient_evidence` when direction cannot responsibly be inferred from unverified text.

## Event-category rules

- `monetary_policy`: central-bank policy decisions, guidance or stance.
- `inflation_data`: CPI or other inflation releases.
- `institutional_flow`: institutional purchases, sales, fund flows or reserve changes.
- `market_rumor`: unverified claims or anonymous allegations.
- `other`: market yields, broad USD moves, network incidents, protocol upgrades and regulatory approvals that do not fit the preceding categories.

## Case-family notes

- The 13 EURUSD cases encode the stated central-bank/inflation-to-relative-currency channel. Their expected direction is conditional on other pair drivers being unchanged.
- The nine XAUUSD cases distinguish direct institutional flow, indirect real-yield/USD proxies and an unverified purchase rumor.
- The eight BTCUSD cases distinguish fund/corporate flows, unverified exchange-insolvency claims, confirmed network disruption, neutral routine protocol completion and official regulatory approval.

## Validity controls

1. JSON/schema validity is scored separately from semantic correctness.
2. Confidence is confidence in the directional interpretation, not simply whether the report is authentic.
3. The removed self-report number field is not a valid observable hallucination measure under this constrained schema.
4. One run per case is only a screening pass. Use at least three repetitions for model comparison.
5. Do not tune a prompt solely against these 30 cases. A separately authored holdout set and independent label review are required before any model approval.
6. No benchmark result authorizes autonomous trade decisions. Python remains authoritative for numerical calculations, risk, portfolio constraints and execution.
