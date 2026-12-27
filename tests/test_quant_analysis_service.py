"""Integration tests for point-in-time quantitative analysis."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_02_quant_analysis.indicators import PriceBar
from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.data.models import Base, DatasetSnapshot, FeatureSet, MarketRecord
from app.data.point_in_time import PointInTimeDataService
from app.data.snapshots import SnapshotService, market_record_snapshot_member
from app.domain.enums import Timeframe
from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def test_quant_service_uses_only_closed_point_in_time_bars() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="fixture",
                    source_metadata={"bar_status": "closed"},
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()

        result = QuantAnalysisService(session).analyze(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )

    assert result.sample_size == 2
    assert result.as_of_utc == as_of
    assert result.instrument == "EURUSD"
    assert result.timeframe is Timeframe.M5


def test_quant_service_rejects_naive_as_of_boundary() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        try:
            QuantAnalysisService(session).analyze(
                instrument="EURUSD",
                timeframe=Timeframe.M5,
                as_of_utc=datetime(2026, 12, 21, 10, 12),
            )
        except ValueError as exc:
            assert "UTC-aware" in str(exc)
        else:
            raise AssertionError("naive as-of timestamp must fail closed")


def test_quant_service_supports_explicit_bar_close_replay() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"replay-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of + timedelta(days=1),
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="MetaTrader5",
                    source_metadata={"bar_status": "closed"},
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()

        result = QuantAnalysisService(session).analyze(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
            availability_mode="bar_close_replay",
            replay_delay=timedelta(seconds=2),
        )

    assert result.sample_size == 2
    assert result.as_of_utc == as_of


def test_quant_service_persists_idempotent_features_with_verified_source_snapshot() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"persist-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="fixture",
                    source_metadata={"bar_status": "closed"},
                )
                for index, open_time in enumerate(opens)
            ]
        )
        session.commit()
        service = QuantAnalysisService(session)
        first = service.analyze_and_persist(
            instrument="EURUSD", timeframe=Timeframe.M5, as_of_utc=as_of
        )
        second = service.analyze_and_persist(
            instrument="EURUSD", timeframe=Timeframe.M5, as_of_utc=as_of
        )
        third = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
            replay_delay=timedelta(days=1),
        )
        session.commit()
        assert first.snapshot_id == second.snapshot_id == third.snapshot_id
        assert first.feature_set_id == second.feature_set_id == third.feature_set_id
        assert first.features.sample_size == 2
        snapshot = session.get(DatasetSnapshot, first.snapshot_id)
        feature_set = session.get(FeatureSet, first.feature_set_id)
        assert snapshot is not None and SnapshotService.verify(snapshot)
        assert snapshot.query_spec["manifest_version"] == "market-member-v1"
        assert feature_set is not None
        assert feature_set.source_snapshot_id == snapshot.id
        assert feature_set.feature_values["sample_size"] == 2
        assert len(snapshot.member_manifest) == 2
        visible_records = PointInTimeDataService(session).market_records(
            as_of_utc=as_of,
            instrument="EURUSD",
            timeframe=Timeframe.M5.value,
            availability_mode="observed",
        )
        closed_visible_records = []
        for record in visible_records:
            open_time = record.event_time_utc
            if open_time.tzinfo is None:
                open_time = open_time.replace(tzinfo=UTC)
            else:
                open_time = open_time.astimezone(UTC)
            if open_time + timedelta(minutes=5) <= as_of:
                closed_visible_records.append(record)
        assert len(closed_visible_records) == 2
        assert snapshot.member_manifest == [
            market_record_snapshot_member(record) for record in closed_visible_records
        ]
        assert all("#r" in member["record_id"] for member in snapshot.member_manifest)
        assert session.query(DatasetSnapshot).count() == 1
        assert session.query(FeatureSet).count() == 1
    engine.dispose()


def _market_bars(
    *,
    highs: list[Decimal],
    lows: list[Decimal],
    closes: list[Decimal],
    times: list[datetime] | None = None,
) -> list[PriceBar]:
    start = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    return [
        PriceBar(
            open_time_utc=(
                times[index] if times is not None else start + timedelta(minutes=5 * index)
            ),
            open=closes[index],
            high=highs[index],
            low=lows[index],
            close=closes[index],
        )
        for index in range(len(closes))
    ]


def test_quant_features_calculate_wilder_adx_and_directional_movement() -> None:
    bars = _market_bars(
        highs=[Decimal("101") + Decimal(index) for index in range(40)],
        lows=[Decimal("99") + Decimal(index) for index in range(40)],
        closes=[Decimal("100") + Decimal(index) for index in range(40)],
    )
    from app.agents.agent_02_quant_analysis.indicators import calculate_features

    features = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert features.values["adx_14"] == Decimal(100)
    assert features.values["plus_di_14"] > features.values["minus_di_14"]


def test_quant_features_identify_higher_highs_and_higher_lows() -> None:
    highs = [Decimal("101")] * 30
    lows = [Decimal("99")] * 30
    closes = [Decimal("100")] * 30
    highs[5], highs[13], highs[21] = Decimal("105"), Decimal("107"), Decimal("109")
    lows[9], lows[17], lows[25] = Decimal("95"), Decimal("97"), Decimal("98")
    bars = _market_bars(highs=highs, lows=lows, closes=closes)
    from app.agents.agent_02_quant_analysis.indicators import calculate_features

    features = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert features.values["swing_high_latest"] == Decimal("109")
    assert features.values["swing_high_previous"] == Decimal("107")
    assert features.values["swing_low_latest"] == Decimal("98")
    assert features.values["swing_low_previous"] == Decimal("97")
    assert features.values["market_structure"] == "bullish"


def test_quant_features_distinguish_breakout_from_fakeout_candidate() -> None:
    highs = [Decimal("102")] * 20
    lows = [Decimal("98")] * 20
    closes = [Decimal("100")] * 20
    highs[10] = Decimal("110")
    lows[10] = Decimal("99")
    highs[-1] = Decimal("112")
    closes[-1] = Decimal("111")
    breakout_bars = _market_bars(highs=highs, lows=lows, closes=closes)
    from app.agents.agent_02_quant_analysis.indicators import calculate_features

    breakout = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=breakout_bars,
        as_of_utc=breakout_bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert breakout.values["breakout_state"] == "bullish_breakout"

    closes[-1] = Decimal("109")
    fakeout_bars = _market_bars(highs=highs, lows=lows, closes=closes)
    fakeout = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=fakeout_bars,
        as_of_utc=fakeout_bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert fakeout.values["breakout_state"] == "bullish_fakeout_candidate"


def test_quant_features_flag_gap_and_stale_bar_candidates() -> None:
    from app.agents.agent_02_quant_analysis.indicators import calculate_features

    start = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    gap_times = [
        start,
        start + timedelta(minutes=5),
        start + timedelta(minutes=15),
        start + timedelta(minutes=20),
    ]
    closes = [Decimal("100")] * len(gap_times)
    bars = _market_bars(
        highs=[Decimal("101")] * len(gap_times),
        lows=[Decimal("99")] * len(gap_times),
        closes=closes,
        times=gap_times,
    )
    gap_result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert gap_result.values["bar_gap_count"] == Decimal(1)
    assert gap_result.values["data_quality_status"] == "gap_candidate"

    stale_result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=25),
    )
    assert stale_result.values["data_quality_status"] == "gap_candidate+stale_candidate"
    assert any(item.startswith("STALE_LAST_BAR_CANDIDATE:") for item in stale_result.warnings)


def test_quant_features_reject_current_forming_bar() -> None:
    from app.agents.agent_02_quant_analysis.indicators import calculate_features

    bars = _market_bars(
        highs=[Decimal("101"), Decimal("102")],
        lows=[Decimal("99"), Decimal("100")],
        closes=[Decimal("100"), Decimal("101")],
    )
    try:
        calculate_features(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=4),
        )
    except ValueError as exc:
        assert "forming bars" in str(exc)
    else:
        raise AssertionError("forming candles must not enter point-in-time features")


def test_quant_service_ignores_forming_quality_flagged_bar_before_quality_validation() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key="valid-closed-bar",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=as_of - timedelta(minutes=10),
                    available_at_utc=as_of - timedelta(minutes=5),
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close="1.1005",
                    source="fixture",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                ),
                MarketRecord(
                    record_key="forming-flagged-bar",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=as_of - timedelta(minutes=2),
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close="1.1005",
                    source="legacy-import",
                    quality_flags=["OHLC_NON_POSITIVE"],
                    source_metadata={"bar_status": "closed"},
                ),
            ]
        )
        session.commit()

        bars = QuantAnalysisService(session).load_closed_bars(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )

    assert len(bars) == 1
    assert bars[0].open_time_utc == as_of - timedelta(minutes=10)
    engine.dispose()


def test_quant_service_snapshot_manifest_uses_shared_market_member_contract() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"manifest-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=as_of - timedelta(minutes=10 - 5 * index),
                    available_at_utc=as_of - timedelta(minutes=5 - 5 * index),
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.100{index}",
                    source="fixture",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                )
                for index in range(2)
            ]
        )
        session.commit()
        result = QuantAnalysisService(session).analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        session.commit()
        snapshot = session.get(DatasetSnapshot, result.snapshot_id)
        assert snapshot is not None
        visible_records = PointInTimeDataService(session).market_records(
            as_of_utc=as_of,
            instrument="EURUSD",
            timeframe=Timeframe.M5.value,
            availability_mode="observed",
        )
        assert snapshot.member_manifest == [
            market_record_snapshot_member(record) for record in visible_records
        ]
    engine.dispose()


def test_quant_service_reuses_legacy_agent_02_snapshot_identity_for_agent_06() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"legacy-manifest-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=as_of - timedelta(minutes=12 - 5 * index),
                    available_at_utc=as_of - timedelta(minutes=7 - 5 * index),
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.100{index}",
                    source="fixture",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                )
                for index in range(2)
            ]
        )
        session.commit()
        service = QuantAnalysisService(session)
        legacy = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
            snapshot_manifest_version=None,
        )
        repeated = service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
            snapshot_manifest_version=None,
        )
        session.commit()
        snapshot = session.get(DatasetSnapshot, legacy.snapshot_id)
        assert snapshot is not None
        assert "manifest_version" not in snapshot.query_spec
        assert snapshot.query_spec["replay_delay_seconds"] == 2.0
        assert all(":" in member["record_id"] for member in snapshot.member_manifest)
        assert legacy.snapshot_id == repeated.snapshot_id
        assert legacy.feature_set_id == repeated.feature_set_id
    engine.dispose()


def test_quant_service_rejects_quality_flagged_closed_bar() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 10, tzinfo=UTC)
    with Session(engine) as session:
        session.add_all(
            [
                MarketRecord(
                    record_key=f"flagged-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=as_of - timedelta(minutes=10 - 5 * index),
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close="1.1005",
                    source="legacy-import",
                    quality_flags=["OHLC_NON_POSITIVE"],
                    source_metadata={"bar_status": "closed"},
                )
                for index in range(2)
            ]
        )
        session.commit()
        with pytest.raises(ValueError, match="quality flags"):
            QuantAnalysisService(session).analyze(
                instrument="EURUSD",
                timeframe=Timeframe.M5,
                as_of_utc=as_of,
            )
    engine.dispose()


def test_quant_feature_persistence_is_recoverable_after_outer_transaction_rollback() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    as_of = datetime(2026, 12, 21, 10, 12, tzinfo=UTC)
    opens = (
        as_of - timedelta(minutes=12),
        as_of - timedelta(minutes=7),
        as_of - timedelta(minutes=2),
    )
    with Session(engine) as seed_session:
        seed_session.add_all(
            [
                MarketRecord(
                    record_key=f"rollback-bar-{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=Timeframe.M5.value,
                    event_time_utc=open_time,
                    available_at_utc=as_of,
                    open="1.1000",
                    high="1.1010",
                    low="1.0990",
                    close=f"1.{1001 + index:04d}",
                    source="fixture",
                    source_metadata={"bar_status": "closed"},
                )
                for index, open_time in enumerate(opens)
            ]
        )
        seed_session.commit()

    with Session(engine) as interrupted_session:
        # SQLite's legacy transaction mode does not emit BEGIN for SELECT;
        # start the physical outer transaction before nested savepoints.
        interrupted_session.connection().exec_driver_sql("BEGIN")
        QuantAnalysisService(interrupted_session).analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        assert interrupted_session.query(DatasetSnapshot).count() == 1
        assert interrupted_session.query(FeatureSet).count() == 1
        interrupted_session.rollback()

    with Session(engine) as recovery_session:
        assert recovery_session.query(DatasetSnapshot).count() == 0
        assert recovery_session.query(FeatureSet).count() == 0
        recovered = QuantAnalysisService(recovery_session).analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        recovery_session.commit()
        assert recovered.snapshot_id > 0
        assert recovered.feature_set_id > 0

    with Session(engine) as restarted_session:
        reused = QuantAnalysisService(restarted_session).analyze_and_persist(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            as_of_utc=as_of,
        )
        assert reused.snapshot_id == recovered.snapshot_id
        assert reused.feature_set_id == recovered.feature_set_id
        assert restarted_session.query(DatasetSnapshot).count() == 1
        assert restarted_session.query(FeatureSet).count() == 1

    engine.dispose()
