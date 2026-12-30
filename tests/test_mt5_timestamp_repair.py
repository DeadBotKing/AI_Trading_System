"""Append-only correction tests for legacy MT5 broker-wall-time imports."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.adapters.mt5.client import Mt5Bar
from app.dashboard.queries import market_records as dashboard_market_records
from app.data.models import Base, MarketRecord
from app.data.point_in_time import PointInTimeDataService
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import export_bars_csv, persist_bars
from app.services.mt5_timestamp_repair import reconcile_legacy_mt5_timestamps
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


def _session() -> tuple[object, Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def _legacy_bar(
    *, source_epoch: int | None = None, open_price: Decimal = Decimal("1.1")
) -> MarketRecord:
    source_epoch = source_epoch or int(datetime(2026, 1, 1, 0, 0, tzinfo=UTC).timestamp())
    broker_wall = datetime.fromtimestamp(source_epoch, tz=UTC).replace(tzinfo=None)
    legacy_event = broker_wall.replace(tzinfo=ZoneInfo("Europe/Athens")).astimezone(UTC)
    return MarketRecord(
        record_key=f"mt5:EURUSD:M5:{legacy_event.isoformat()}",
        revision_no=1,
        record_kind="bar",
        instrument="EURUSD",
        timeframe="M5",
        event_time_utc=legacy_event,
        available_at_utc=datetime(2026, 1, 2, 0, 0, tzinfo=UTC),
        open=open_price,
        high=open_price + Decimal("0.1"),
        low=open_price - Decimal("0.1"),
        close=open_price + Decimal("0.05"),
        volume=Decimal("0"),
        tick_volume=100,
        spread_points=2,
        source="MetaTrader5",
        quality_flags=[],
        source_metadata={
            "source_time_epoch": source_epoch,
            "broker_timezone": "Europe/Athens",
            "bar_status": "closed",
        },
    )


def _legacy_tick() -> MarketRecord:
    source_epoch_ms = int(datetime(2026, 1, 1, 0, 0, tzinfo=UTC).timestamp() * 1000)
    broker_wall = datetime.fromtimestamp(source_epoch_ms / 1000.0, tz=UTC).replace(tzinfo=None)
    legacy_event = broker_wall.replace(tzinfo=ZoneInfo("Europe/Athens")).astimezone(UTC)
    return MarketRecord(
        record_key=f"mt5:EURUSD:tick:{legacy_event.isoformat()}",
        revision_no=1,
        record_kind="tick",
        instrument="EURUSD",
        timeframe=None,
        event_time_utc=legacy_event,
        available_at_utc=datetime(2026, 1, 2, 0, 0, tzinfo=UTC),
        bid=Decimal("1.1"),
        ask=Decimal("1.1002"),
        source="MetaTrader5",
        quality_flags=[],
        source_metadata={
            "source_time_epoch_ms": source_epoch_ms,
            "broker_timezone": "Europe/Athens",
        },
    )


def test_legacy_mt5_repair_is_dry_run_by_default_and_append_only(tmp_path) -> None:
    engine, session = _session()
    now = datetime(2026, 2, 1, 0, 0, tzinfo=UTC)
    try:
        old = _legacy_bar()
        old_key = old.record_key
        old_tick = _legacy_tick()
        old_tick_key = old_tick.record_key
        session.add_all([old, old_tick])
        session.commit()

        dry_run = reconcile_legacy_mt5_timestamps(session, apply=False, now_utc=now)
        assert dry_run.applied is False
        assert dry_run.candidates == 2
        assert dry_run.corrected_records == 0
        assert dry_run.superseded_records == 0
        assert len(session.scalars(select(MarketRecord)).all()) == 2

        applied = reconcile_legacy_mt5_timestamps(session, apply=True, now_utc=now)
        session.commit()
        assert applied.applied is True
        assert applied.candidates == 2
        assert applied.corrected_records == 2
        assert applied.superseded_records == 2

        old_revisions = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key == old_key)
            .order_by(MarketRecord.revision_no)
        ).all()
        assert [row.revision_no for row in old_revisions] == [1, 2]
        assert old_revisions[1].source_metadata["timestamp_superseded"] is True
        assert "MT5_LEGACY_TIMESTAMP_SUPERSEDED" in old_revisions[1].quality_flags

        corrected_key = "mt5:EURUSD:M5:2026-01-01T00:00:00+00:00"
        corrected = session.scalar(
            select(MarketRecord).where(MarketRecord.record_key == corrected_key)
        )
        assert corrected is not None
        assert corrected.event_time_utc.replace(tzinfo=UTC) == datetime(
            2026, 1, 1, 0, 0, tzinfo=UTC
        )
        assert corrected.available_at_utc.replace(tzinfo=UTC) == now
        assert corrected.source_metadata["timestamp_policy"] == "mt5_utc_epoch_v1"
        assert corrected.source_metadata["timestamp_corrected_from_record_key"] == old_key

        observed = PointInTimeDataService(session).market_records(
            as_of_utc=now + timedelta(seconds=1),
            instrument="EURUSD",
            timeframe="M5",
        )
        assert [row.record_key for row in observed] == [corrected_key]

        before_repair = PointInTimeDataService(session).market_records(
            as_of_utc=datetime(2026, 1, 10, tzinfo=UTC),
            instrument="EURUSD",
            timeframe="M5",
        )
        assert before_repair == []

        replay = PointInTimeDataService(session).market_records(
            as_of_utc=datetime(2026, 1, 1, 0, 5, 2, tzinfo=UTC),
            instrument="EURUSD",
            timeframe="M5",
            availability_mode="bar_close_replay",
        )
        assert [row.record_key for row in replay] == [corrected_key]

        old_tick_revisions = session.scalars(
            select(MarketRecord)
            .where(MarketRecord.record_key == old_tick_key)
            .order_by(MarketRecord.revision_no)
        ).all()
        assert [row.revision_no for row in old_tick_revisions] == [1, 2]
        assert old_tick_revisions[1].source_metadata["timestamp_superseded"] is True

        corrected_tick_key = "mt5:EURUSD:tick:2026-01-01T00:00:00+00:00"
        corrected_tick = session.scalar(
            select(MarketRecord).where(MarketRecord.record_key == corrected_tick_key)
        )
        assert corrected_tick is not None
        assert corrected_tick.event_time_utc.replace(tzinfo=UTC) == datetime(
            2026, 1, 1, 0, 0, tzinfo=UTC
        )
        assert corrected_tick.source_metadata["timestamp_corrected_from_record_key"] == old_tick_key

        all_observed = PointInTimeDataService(session).market_records(
            as_of_utc=now + timedelta(seconds=1),
            instrument="EURUSD",
        )
        assert {row.record_key for row in all_observed} == {
            corrected_key,
            corrected_tick_key,
        }

        from scripts.run_forecast_cycle import latest_quote

        quote, quote_as_of = latest_quote(
            session,
            instrument="EURUSD",
            now_utc=now + timedelta(seconds=1),
        )
        assert quote is not None
        assert quote.observed_at_utc == now
        assert quote_as_of.replace(tzinfo=UTC) == now

        assert len(dashboard_market_records(session, instrument="EURUSD")) == 2
        export = export_bars_csv(
            session,
            "EURUSD",
            Timeframe.M5,
            tmp_path / "repaired.csv",
        )
        assert export.rows_exported == 1

        repeated = reconcile_legacy_mt5_timestamps(
            session, apply=True, now_utc=now + timedelta(minutes=1)
        )
        assert repeated.candidates == 0
        assert repeated.corrected_records == 0
        assert repeated.superseded_records == 0
        assert repeated.already_superseded == 2
        assert repeated.already_correct == 2
        assert len(session.scalars(select(MarketRecord)).all()) == 6
    finally:
        session.close()
        engine.dispose()


def test_legacy_bar_without_status_uses_availability_as_close_evidence() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        source_event = datetime.fromtimestamp(row.source_metadata["source_time_epoch"], tz=UTC)
        row.source_metadata.pop("bar_status")
        row.available_at_utc = source_event + timedelta(minutes=5)
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session, now_utc=datetime(2026, 2, 1, tzinfo=UTC)
        )

        assert report.candidates == 1
        assert report.skipped == 0
    finally:
        session.close()
        engine.dispose()


def test_legacy_bar_without_status_before_close_is_not_repaired() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        source_event = datetime.fromtimestamp(row.source_metadata["source_time_epoch"], tz=UTC)
        row.source_metadata.pop("bar_status")
        row.available_at_utc = source_event + timedelta(minutes=4)
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session, now_utc=datetime(2026, 2, 1, tzinfo=UTC)
        )

        assert report.candidates == 0
        assert report.skipped_by_reason == {"bar_not_proven_closed_or_invalid_timeframe": 1}
    finally:
        session.close()
        engine.dispose()


def test_legacy_bar_forming_status_is_never_repaired() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        row.source_metadata["bar_status"] = "forming"
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session, now_utc=datetime(2026, 2, 1, tzinfo=UTC)
        )

        assert report.candidates == 0
        assert report.skipped_by_reason == {"bar_not_proven_closed_or_invalid_timeframe": 1}
    finally:
        session.close()
        engine.dispose()


def test_legacy_daily_bar_without_explicit_closed_status_is_not_repaired() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        row.timeframe = "D1"
        row.record_key = (
            f"mt5:{row.instrument}:D1:{row.event_time_utc.replace(tzinfo=UTC).isoformat()}"
        )
        row.source_metadata.pop("bar_status")
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session, now_utc=datetime(2026, 2, 1, tzinfo=UTC)
        )

        assert report.candidates == 0
        assert report.skipped_by_reason == {"bar_not_proven_closed_or_invalid_timeframe": 1}
    finally:
        session.close()
        engine.dispose()


def test_legacy_bar_series_repairs_shifted_key_collisions_without_losing_rows() -> None:
    engine, session = _session()
    now = datetime(2026, 2, 1, tzinfo=UTC)
    base_epoch = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp())
    try:
        # A four-hour sequence shifted back by the old UTC+2 reinterpretation.
        # The first half's corrected canonical keys are occupied by the second
        # half's legacy keys; all rows are independently proven legacy records.
        legacy_rows = [
            _legacy_bar(
                source_epoch=base_epoch + index * 300,
                open_price=Decimal("1.1") + Decimal(index) / Decimal("10000"),
            )
            for index in range(49)
        ]
        session.add_all(legacy_rows)
        session.commit()

        dry_run = reconcile_legacy_mt5_timestamps(session, now_utc=now)
        assert dry_run.applied is False
        assert dry_run.candidates == 49
        assert dry_run.skipped == 0

        applied = reconcile_legacy_mt5_timestamps(session, apply=True, now_utc=now)
        session.commit()
        assert applied.candidates == 49
        assert applied.corrected_records == 49
        assert applied.superseded_records == 49
        assert applied.skipped == 0

        corrected_rows = PointInTimeDataService(session).market_records(
            as_of_utc=now + timedelta(seconds=1),
            instrument="EURUSD",
            timeframe="M5",
        )
        assert len(corrected_rows) == 49
        assert len({row.event_time_utc for row in corrected_rows}) == 49
        assert sum(row.record_key.startswith("mt5:utc-repair-v1:") for row in corrected_rows) == 25

        repaired = next(
            row for row in corrected_rows if row.record_key.startswith("mt5:utc-repair-v1:")
        )
        assert repaired.open is not None
        assert repaired.high is not None
        assert repaired.low is not None
        assert repaired.close is not None
        assert repaired.volume is not None
        assert repaired.tick_volume is not None
        assert repaired.spread_points is not None
        repeated_bar = Mt5Bar(
            instrument=repaired.instrument,
            timeframe=Timeframe.M5,
            open_time_utc=repaired.event_time_utc.replace(tzinfo=UTC),
            available_at_utc=now + timedelta(minutes=1),
            open=repaired.open,
            high=repaired.high,
            low=repaired.low,
            close=repaired.close,
            tick_volume=repaired.tick_volume,
            spread_points=repaired.spread_points,
            real_volume=repaired.volume,
            quality_flags=(),
            source_time_epoch=int(repaired.source_metadata["source_time_epoch"]),
            broker_open_time=None,
            broker_timezone="Europe/Athens",
        )
        reingestion = persist_bars(session, [repeated_bar])
        assert reingestion.duplicates == 1
        assert reingestion.revised == 0
    finally:
        session.close()
        engine.dispose()


def test_legacy_mt5_repair_skips_rows_not_matching_the_old_policy() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        row.event_time_utc += timedelta(minutes=1)
        session.add(row)
        session.commit()
        report = reconcile_legacy_mt5_timestamps(
            session,
            apply=True,
            now_utc=datetime(2026, 2, 1, tzinfo=UTC),
        )
        assert report.candidates == 0
        assert report.corrected_records == 0
        assert report.superseded_records == 0
        assert report.skipped == 1
        assert len(session.scalars(select(MarketRecord)).all()) == 1
    finally:
        session.close()
        engine.dispose()


def test_existing_corrected_tick_payload_is_accepted_and_old_key_is_superseded() -> None:
    engine, session = _session()
    now = datetime(2026, 2, 1, 0, 0, tzinfo=UTC)
    try:
        old = _legacy_tick()
        corrected_time = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        corrected_key = f"mt5:EURUSD:tick:{corrected_time.isoformat()}"
        corrected = MarketRecord(
            record_key=corrected_key,
            revision_no=1,
            record_kind="tick",
            instrument="EURUSD",
            timeframe=None,
            event_time_utc=corrected_time,
            available_at_utc=old.available_at_utc,
            bid=old.bid,
            ask=old.ask,
            source="MetaTrader5",
            quality_flags=[],
            source_metadata={"timestamp_policy": "mt5_utc_epoch_v1"},
        )
        session.add_all([old, corrected])
        session.commit()

        report = reconcile_legacy_mt5_timestamps(session, apply=True, now_utc=now)
        session.commit()

        assert report.candidates == 1
        assert report.candidates_by_kind == {"tick": 1}
        assert report.corrected_records == 0
        assert report.superseded_records == 1
        old_latest = session.scalar(
            select(MarketRecord)
            .where(MarketRecord.record_key == old.record_key)
            .order_by(MarketRecord.revision_no.desc())
        )
        assert old_latest is not None
        assert old_latest.source_metadata["timestamp_superseded"] is True
        assert old_latest.source_metadata["superseded_by_record_key"] == corrected_key
    finally:
        session.close()
        engine.dispose()


def test_repair_reports_skip_reasons_and_candidate_record_kinds() -> None:
    engine, session = _session()
    try:
        valid_tick = _legacy_tick()
        invalid_bar = _legacy_bar()
        invalid_bar.source_metadata = {
            "broker_timezone": "Europe/Athens",
            "bar_status": "closed",
        }
        session.add_all([valid_tick, invalid_bar])
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session,
            now_utc=datetime(2026, 2, 1, tzinfo=UTC),
        )

        assert report.candidates == 1
        assert report.candidates_by_kind == {"tick": 1}
        assert report.skipped == 1
        assert report.skipped_by_reason == {"bar_epoch_missing_or_invalid": 1}
    finally:
        session.close()
        engine.dispose()


def test_timestamp_policy_metadata_alone_is_not_proof_of_correctness() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        source_event = datetime.fromtimestamp(row.source_metadata["source_time_epoch"], tz=UTC)
        row.event_time_utc = source_event
        row.record_key = f"mt5:{row.instrument}:{row.timeframe}:{source_event.isoformat()}"
        row.source_metadata["timestamp_policy"] = "mt5_utc_epoch_v1"
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(session, now_utc=datetime(2026, 2, 1, tzinfo=UTC))

        assert report.already_correct == 0
        assert report.skipped == 1
        assert report.skipped_by_reason == {"invalid_timestamp_policy_provenance": 1}
        assert len(session.scalars(select(MarketRecord)).all()) == 1
    finally:
        session.close()
        engine.dispose()


def test_timestamp_policy_rejects_mismatched_canonical_key_and_event_metadata() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        source_event = datetime.fromtimestamp(row.source_metadata["source_time_epoch"], tz=UTC)
        original_event = row.event_time_utc.replace(tzinfo=UTC)
        row.event_time_utc = source_event
        row.record_key = f"mt5:{row.instrument}:{row.timeframe}:1999-01-01T00:00:00+00:00"
        row.source_metadata.update(
            {
                "timestamp_policy": "mt5_utc_epoch_v1",
                "timestamp_correction": "legacy_broker_wall_time_reinterpretation",
                "timestamp_corrected_from_record_key": (
                    f"mt5:{row.instrument}:{row.timeframe}:{original_event.isoformat()}"
                ),
                "original_event_time_utc": original_event.isoformat(),
                "corrected_record_key": (
                    f"mt5:{row.instrument}:{row.timeframe}:{source_event.isoformat()}"
                ),
                "corrected_event_time_utc": "1999-01-01T00:00:00+00:00",
            }
        )
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(session, now_utc=datetime(2026, 2, 1, tzinfo=UTC))

        assert report.already_correct == 0
        assert report.skipped == 1
        assert report.skipped_by_reason == {"invalid_timestamp_policy_provenance": 1}
    finally:
        session.close()
        engine.dispose()


def test_legacy_record_with_noncanonical_source_key_is_never_repaired() -> None:
    engine, session = _session()
    try:
        row = _legacy_bar()
        row.record_key = "mt5:EURUSD:M5:incorrect-key"
        session.add(row)
        session.commit()

        report = reconcile_legacy_mt5_timestamps(
            session,
            apply=True,
            now_utc=datetime(2026, 2, 1, tzinfo=UTC),
        )

        assert report.candidates == 0
        assert report.corrected_records == 0
        assert report.superseded_records == 0
        assert report.skipped_by_reason == {"invalid_source_record_key": 1}
        assert len(session.scalars(select(MarketRecord)).all()) == 1
    finally:
        session.close()
        engine.dispose()
