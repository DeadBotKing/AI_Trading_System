# MT5 and broker time policy (M3)

## Canonical time model

- Persisted event, availability, ingestion, orchestration, and evaluation timestamps are UTC.
- Market-session boundaries and candle alignment use the configured broker IANA timezone.
- UI presentation may show UTC, broker-local time, or the operator's local timezone.
- The Windows timezone is not used to interpret MT5 timestamps.

## Alpari v1 configuration

The initial broker timezone is `Europe/Athens`, matching the observed Alpari server schedule (UTC+2 winter / UTC+3 summer). It is an explicit adapter setting, not a hard-coded offset. If broker documentation or observed server behavior changes, update the configured IANA zone.

## Source provenance

MT5 epoch values are retained in market-record `source_metadata`, alongside the broker timezone and broker-local timestamp. Normalized UTC values are used for database ordering and point-in-time queries.

## DST safety

Nonexistent and ambiguous broker wall-clock timestamps are rejected rather than guessed. This deliberately fails closed during DST transition ambiguity; it avoids silently shifting a candle by an hour. A later broker-specific sequence reconciliation may resolve repeated-hour data using additional authoritative metadata.

## Point-in-time safety

- A bar whose normalized open time is later than the adapter's UTC observation time is rejected.
- `available_at_utc` is the actual UTC observation/ingestion time, never rewritten to satisfy a database constraint.
- The database check `available_at_utc >= event_time_utc` remains mandatory.
- Historical tests must cover winter, summer, DST gaps/folds, future bars, and provenance persistence.


## Historical replay availability policy

Market-data retrieval has two explicit modes; callers must not silently switch between them:

- `observed` (default): requires `available_at_utc <= as_of_utc` and selects the latest revision actually ingested by that boundary. This is the only mode that represents recorded system knowledge.
- `bar_close_replay`: a synthetic OHLC replay mode for historical bars downloaded from MT5. A bar becomes eligible at its nominal timeframe close plus a configurable non-negative replay delay (default: two seconds). It requires an explicit timeframe and returns bars only; ticks are not eligible.

Replay mode deliberately does not rewrite `available_at_utc`. It selects the first persisted revision for each bar key so a later stored correction is not silently substituted into an earlier replay point. This is still not a full historical market-data archive: the first persisted revision may itself have been downloaded long after the event, and MT5 may have revised historical bars before that download. Therefore replay results must be labelled as synthetic bar-close replay, not as proof of the exact information available to a trader at that historical moment.

Backtest manifests should record at least the availability mode, timeframe, replay delay, source, dataset snapshot/hash, and the known limitation that historical revisions/publication timing were not archived. The observed mode remains mandatory for live analysis and any claim about actual system knowledge at a past timestamp.

The replay close calculation uses nominal timeframe durations. It does not infer exchange sessions, holidays, or broker-specific shortened candles; those require a separate calendar-aware policy before being used for execution-grade evaluation.
