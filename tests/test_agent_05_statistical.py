"""Tests for Agent 5's deterministic statistical forecasting baseline."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_02_quant_analysis.indicators import PriceBar
from app.agents.agent_05_forecasting.statistical import StatisticalForecaster
from app.domain.enums import Timeframe

START = datetime(2026, 1, 1, tzinfo=UTC)


def _bars(count: int = 40) -> tuple[PriceBar, ...]:
    return tuple(
        PriceBar(
            open_time_utc=START + timedelta(minutes=5 * index),
            open=Decimal("100") + Decimal(index),
            high=Decimal("102") + Decimal(index),
            low=Decimal("99") + Decimal(index),
            close=Decimal("101") + Decimal(index),
        )
        for index in range(count)
    )


def test_statistical_forecast_returns_naive_drift_and_ordered_intervals() -> None:
    bars = _bars()
    as_of = bars[-1].open_time_utc + timedelta(minutes=5)
    result = StatisticalForecaster().forecast(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=as_of,
        horizon_bars=12,
    )

    assert result.instrument == "EURUSD"
    assert result.timeframe == "M5"
    assert result.naive_price == bars[-1].close
    assert result.sample_size == len(bars) - 1
    assert result.lower_95 <= result.lower_80 <= result.upper_80 <= result.upper_95
    assert result.drift_price > result.naive_price
    assert result.target_time_utc == as_of + timedelta(minutes=5 * 12)
    assert result.model_version == "log-return-gaussian-baseline-v1"
    assert "not calibrated confidence guarantees" in result.assumptions[2]


def test_statistical_forecast_rejects_insufficient_history() -> None:
    bars = _bars(20)
    with pytest.raises(ValueError, match="closed bars are required"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
            horizon_bars=5,
        )


def test_statistical_forecast_rejects_forming_bar() -> None:
    bars = _bars()
    with pytest.raises(ValueError, match="forming or future"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=4),
            horizon_bars=5,
        )


def test_statistical_forecast_rejects_duplicate_or_out_of_order_bars() -> None:
    bars = list(_bars())
    bars[10] = bars[9]
    with pytest.raises(ValueError, match="strictly chronological"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
            horizon_bars=5,
        )


def test_statistical_forecast_rejects_invalid_ohlc() -> None:
    bars = list(_bars())
    bars[15] = PriceBar(
        open_time_utc=bars[15].open_time_utc,
        open=Decimal("110"),
        high=Decimal("105"),
        low=Decimal("100"),
        close=Decimal("104"),
    )
    with pytest.raises(ValueError, match="high is inconsistent"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
            horizon_bars=5,
        )


def test_statistical_forecast_requires_utc_as_of_timestamp() -> None:
    bars = _bars()
    with pytest.raises(ValueError, match="UTC-aware"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=datetime(2026, 1, 2),
            horizon_bars=5,
        )


def test_statistical_forecast_rejects_irregular_or_stale_quality_status() -> None:
    bars = _bars()
    with pytest.raises(ValueError, match="irregular or stale"):
        StatisticalForecaster().forecast(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
            horizon_bars=5,
            data_quality_status="irregular_cadence_candidate",
        )


def test_statistical_forecast_keeps_unclassified_gap_as_explicit_assumption() -> None:
    bars = _bars()
    result = StatisticalForecaster().forecast(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
        horizon_bars=5,
        data_quality_status="gap_candidate",
    )

    assert "market data quality status: gap_candidate" in result.assumptions
    assert "unclassified gaps are not assumed to be market closures" in result.assumptions


def test_statistical_forecast_horizon_is_anchored_to_the_as_of_timestamp() -> None:
    bars = _bars()
    as_of = bars[-1].open_time_utc + timedelta(minutes=7)
    result = StatisticalForecaster().forecast(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=as_of,
        horizon_bars=12,
    )

    assert result.target_time_utc == as_of + timedelta(minutes=60)
