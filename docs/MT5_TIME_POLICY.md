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
