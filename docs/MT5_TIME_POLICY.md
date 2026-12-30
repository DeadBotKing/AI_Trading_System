# MT5 and broker time policy (M3)

## Canonical time model

- MetaTrader 5 Python API bar/tick epoch fields are Unix timestamps in **UTC**. Convert them directly with `datetime.fromtimestamp(epoch, tz=UTC)`.
- Date arguments passed to MT5 range/history APIs must be UTC-aware. Do not shift them to broker-local time or strip a local timezone before calling MT5.
- Persisted event, availability, ingestion, orchestration and evaluation timestamps are UTC.
- Broker-local time is derived from the UTC instant using the configured IANA zone. It is presentation/session metadata only; it is never used to reinterpret an MT5 epoch.
- UI presentation may show UTC, broker-local time or the operator's local timezone. The Windows host timezone must not affect data interpretation.

Official API references:
- [MQL5 Python copy_rates_range](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py) — explicitly states returned data are UTC and request datetimes should be UTC.
- [MQL5 Python copy_rates_from_pos](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py) — bar index zero is the current bar; index one is the most recent completed bar.

## Broker timezone configuration

`MT5_BROKER_TIMEZONE` is an IANA timezone setting used only to render broker-local timestamps and retain provenance. The default v1 value is `Europe/Athens`, based on the observed Alpari server schedule (UTC+2 winter / UTC+3 summer). It is configurable; it is not an epoch offset. Change it only after confirming the broker's timezone. Invalid IANA zones fail at client construction.

The adapter retains:
- original MT5 epoch (`source_time_epoch` / `source_time_epoch_ms`);
- normalized UTC event timestamp;
- actual UTC receive/availability timestamp;
- broker-local timestamp rendered from the UTC instant;
- configured broker IANA timezone.

## DST safety

A Unix epoch identifies one absolute instant and is not ambiguous at a DST fold. Therefore, MT5 epoch conversion must not reject valid UTC timestamps merely because their broker-local rendering occurs in a repeated or skipped wall-clock hour. Ambiguity exists only when converting a *naive local wall-clock value* to an instant; the adapter does not perform that conversion. `zoneinfo` handles broker-local display from UTC correctly.

## Point-in-time safety

- A bar whose normalized open time is later than the adapter's UTC observation time is rejected.
- `available_at_utc` is the actual UTC observation/ingestion time, never rewritten to satisfy a database constraint.
- The database check `available_at_utc >= event_time_utc` remains mandatory.
- The current forming candle (MT5 bar index 0) is excluded from historical ingestion; `copy_rates_from_pos` starts at index 1 and a second close-time check protects against inconsistent terminal responses.
- Historical tests cover UTC epochs, winter/summer broker-local rendering, range-request UTC arguments, future bars, closed-candle selection and provenance persistence.

## Historical replay availability policy

Market-data retrieval has two explicit modes; callers must not silently switch between them:

- `observed` (default): requires `available_at_utc <= as_of_utc` and selects the latest revision actually ingested by that boundary. This is the only mode that represents recorded system knowledge.
- `bar_close_replay`: a synthetic OHLC replay mode for historical bars downloaded from MT5. A bar becomes eligible at its nominal timeframe close plus a configurable non-negative replay delay (default: two seconds). It requires an explicit timeframe and returns bars only; ticks are not eligible.

Replay mode deliberately does not rewrite `available_at_utc`. It selects the first persisted revision for each bar key so a later stored correction is not silently substituted into an earlier replay point. This is still not a full historical market-data archive: the first persisted revision may itself have been downloaded long after the event, and MT5 may have revised historical bars before that download. Therefore replay results must be labelled as synthetic bar-close replay, not as proof of the exact information available to a trader at that historical moment.

Backtest manifests should record at least the availability mode, timeframe, replay delay, source, dataset snapshot/hash, and the known limitation that historical revisions/publication timing were not archived. The observed mode remains mandatory for live analysis and any claim about actual system knowledge at a past timestamp.

The replay close calculation uses nominal timeframe durations. It does not infer exchange sessions, holidays, or broker-specific shortened candles; those require a separate calendar-aware policy before being used for execution-grade evaluation.


## Legacy database correction after the UTC policy fix

The previous adapter release reinterpreted the UTC-shaped components of MT5 epoch values as broker-local wall time. Historical bars and quote ticks imported by that release may therefore have an incorrect `event_time_utc`. `source_metadata.source_time_epoch` (bars), `source_metadata.source_time_epoch_ms` (ticks) and `source_metadata.broker_timezone` were retained, allowing an exact, conservative identification of rows that match the old conversion.

The repair is append-only and idempotent:
- Default mode is a dry run; it reports candidate rows and sample old/new timestamps without writing.
- `--apply` appends corrected bar/tick rows with UTC event times and `available_at_utc` equal to repair time.
- If a corrected canonical key is occupied by another row independently proven to be part of the same legacy shift, the corrected row uses a deterministic `mt5:utc-repair-v1:` key namespace. This prevents a shifted time series from colliding with itself while preserving the original rows.
- It appends a new revision to each old logical key with `timestamp_superseded=true` and a supersession pointer.
- Point-in-time queries, dashboard market-data queries, latest-quote reads and CSV export exclude keys whose latest revision is a supersession marker.
- A later fresh broker ingestion can reactivate a superseded canonical key by appending a newer non-superseded revision; older markers do not hide that new revision.
- Original rows and revisions are never updated or deleted.
- Rows that do not exactly match the old conversion algorithm, have invalid/missing provenance, or conflict with a non-legacy corrected key are skipped for manual review.
- A canonical destination occupied by another row is movable only when that destination row is independently proven to match the same legacy conversion; otherwise it remains a hard conflict.
- For legacy bars without an explicit `bar_status`, only intraday timeframes with sufficient `available_at_utc` evidence (at or after source open plus the timeframe interval) are eligible. Forming/unknown statuses are rejected; D1/W1 require explicit closure because nominal durations are not session-safe.
- The JSON report includes `candidates_by_kind` and `skipped_by_reason`, so operators can distinguish bars from ticks and see why each non-candidate was excluded.

**Before applying:** take a PostgreSQL backup and inspect the dry-run output.

```powershell
python -m scripts.mt5_reconcile_legacy_utc_timestamps
# Review candidates/samples and take a database backup.
python -m scripts.mt5_reconcile_legacy_utc_timestamps --apply
```

After applying, rerun the doctor and history sync, then inspect corrected UTC timestamps and export. A second apply run should report old keys as already superseded and make no further writes.
