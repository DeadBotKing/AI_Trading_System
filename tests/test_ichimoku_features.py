"""Tests for point-in-time Ichimoku calculations."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.agents.agent_02_quant_analysis.indicators import PriceBar, calculate_features
from app.domain.enums import Timeframe


def _bars(count: int) -> list[PriceBar]:
    start = datetime(2026, 12, 20, tzinfo=UTC)
    result: list[PriceBar] = []
    for index in range(count):
        close = Decimal("100") + Decimal(index) / Decimal("10")
        result.append(
            PriceBar(
                open_time_utc=start + timedelta(minutes=5 * index),
                open=close,
                high=close + Decimal("1"),
                low=close - Decimal("1"),
                close=close,
            )
        )
    return result


def test_ichimoku_features_include_visible_cloud_and_alignment() -> None:
    bars = _bars(100)
    result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )

    assert result.feature_version == "quant-v2"
    assert result.values["ichimoku_tenkan_sen"] is not None
    assert result.values["ichimoku_kijun_sen"] is not None
    assert result.values["ichimoku_senkou_span_a_visible"] is not None
    assert result.values["ichimoku_senkou_span_b_visible"] is not None
    assert result.values["ichimoku_price_vs_cloud"] == "above"
    assert result.values["ichimoku_cloud_bias"] == "bullish"
    assert result.values["ichimoku_tk_state"] == "bullish"
    assert result.values["ichimoku_chikou_state"] == "bullish"


def test_ichimoku_visible_cloud_fails_closed_during_warmup() -> None:
    bars = _bars(60)
    result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )

    assert result.values["ichimoku_senkou_span_a_visible"] is None
    assert result.values["ichimoku_senkou_span_b_visible"] is None
    assert any("ichimoku_senkou_span_a_visible" in item for item in result.warnings)
