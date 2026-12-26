# Agent 2 → Agent 5 → Agent 6 forecast pipeline

## Data contract

The pipeline consumes exactly three persisted Agent 2 analyses: M5, M15 and H1. All three must use the same instrument and UTC as-of boundary. Before forecasting, the pipeline re-runs the point-in-time Agent 2 persistence check against each immutable snapshot and rejects any mismatch in the snapshot, feature-set identity, feature values or source manifest.

Each source feature set remains linked to its dataset snapshot. Forecast records carry both source IDs, timeframe, forecast kind, elapsed horizon in bars, model version and a canonical SHA-256 digest. The database migration adds a unique forecast digest and a PostgreSQL append-only trigger. Legacy forecast rows remain readable with null provenance fields; newly generated forecasts must have complete provenance.

## Forecast stages

For each timeframe the pipeline creates:

1. **Technical forecast:** Agent 5's transparent trend/MACD/RSI/Ichimoku vote baseline. Its agreement score is not a probability.
2. **Scenario forecast:** Agent 5's local-LLM bullish, bearish and neutral scenarios. These are subjective conditional scenarios, not calibrated probabilities.
3. **Statistical forecast:** a log-return random-walk/drift benchmark with assumption-based 80% and 95% intervals.

The default horizon is 60 minutes: M5 uses 12 bars, M15 uses 4 bars and H1 uses 1 bar. The elapsed target time must match across all three timeframes. Other horizons are accepted only when they are positive multiples of 60 minutes and remain within the per-timeframe bar limit. The decision timestamp is refreshed after local-model inference, so a quote that became stale while the models were running cannot pass the proposal freshness guard.

## Run one cycle

Configure `.env` with `TRADING_MODE=demo`, `LIVE_TRADING_ENABLED=false`, an `ENABLED_INSTRUMENTS` entry for the requested broker symbol, PostgreSQL `DATABASE_URL`, and the local Unsloth-compatible `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL`.

```powershell
python -m scripts.run_forecast_cycle --instrument EURUSD_i --horizon-minutes 60
```

The runner connects to the configured demo terminal through the read-only MT5 adapter, reads one current tick, persists it with `persist_quote`, and uses its **availability timestamp** as the point-in-time boundary. The terminal must be running and its demo login/server must match the local configuration. It does not pretend a tick was known at its broker event timestamp before the tick reached the database. Quality-flagged, unavailable or invalid quotes are not used. A missing or stale quote results in NO_TRADE. It never falls back to a candle close as an executable quote.

## Decision and persistence

Agent 6 requires deterministic technical consensus and at least two aligned local-LLM scenario votes. Conflicting or incomplete forecasts fail closed. A directional decision without a fresh quote becomes NO_TRADE. ATR-based entry/stop/target levels are generated only by the existing non-executable proposal builder; risk approval and MT5 order submission remain separate downstream gates.

All nine forecast records and the resulting proposal are written in one savepoint. The caller owns the outer SQLAlchemy transaction and must commit or roll it back. Repeated identical forecast payloads reuse their content-addressed rows. A failed model call occurs before forecast persistence and cannot leave a partial forecast cohort.

## Operational boundary

This pipeline does not place, modify or close broker orders. It does not enable live trading, approve risk or promote model versions. Agent 7 and Agent 8 remain mandatory downstream controls.
