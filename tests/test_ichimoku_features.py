"""Tests for point-in-time Ichimoku calculations."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.agents.agent_02_quant_analysis.indicators import (
    PriceBar,
    _ema,
    calculate_features,
)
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

    assert result.feature_version == "quant-v5"
    assert result.values["ichimoku_tenkan_sen"] is not None
    assert result.values["ichimoku_kijun_sen"] is not None
    assert result.values["ichimoku_senkou_span_a_visible"] is not None
    assert result.values["ichimoku_senkou_span_b_visible"] is not None
    assert result.values["ichimoku_price_vs_cloud"] == "above"
    assert result.values["ichimoku_cloud_bias"] == "bullish"
    assert result.values["ichimoku_tk_state"] == "bullish"
    assert result.values["ichimoku_chikou_state"] == "bullish"

    # At bar 99, the visible cloud must be the value calculated at bar 73,
    # not bar 74 (an off-by-one displacement error).
    source_index = len(bars) - 1 - 26
    source_window = bars[: source_index + 1]
    tenkan_window = source_window[-9:]
    kijun_window = source_window[-26:]
    span_b_window = source_window[-52:]
    tenkan = (max(bar.high for bar in tenkan_window) + min(bar.low for bar in tenkan_window)) / 2
    kijun = (max(bar.high for bar in kijun_window) + min(bar.low for bar in kijun_window)) / 2
    expected_span_a = (tenkan + kijun) / 2
    expected_span_b = (
        max(bar.high for bar in span_b_window) + min(bar.low for bar in span_b_window)
    ) / 2
    assert result.values["ichimoku_senkou_span_a_visible"] == expected_span_a
    assert result.values["ichimoku_senkou_span_b_visible"] == expected_span_b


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


def test_ichimoku_cloud_requires_exactly_78_bars_for_first_visible_value() -> None:
    bars = _bars(77)
    before = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert before.values["ichimoku_senkou_span_a_visible"] is None
    assert before.values["ichimoku_senkou_span_b_visible"] is None

    bars = _bars(78)
    first_visible = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    assert first_visible.values["ichimoku_senkou_span_a_visible"] is not None
    assert first_visible.values["ichimoku_senkou_span_b_visible"] is not None


def test_atr_uses_wilder_smoothing_after_initial_seed() -> None:
    start = datetime(2026, 12, 20, tzinfo=UTC)
    bars = [
        PriceBar(
            open_time_utc=start + timedelta(minutes=5 * index),
            open=Decimal("100"),
            high=Decimal("100") + Decimal(index + 1),
            low=Decimal("100"),
            close=Decimal("100"),
        )
        for index in range(15)
    ]
    result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    expected = (Decimal("7.5") * Decimal(13) + Decimal(15)) / Decimal(14)
    assert result.values["atr_14"] == expected


def test_chikou_uses_prior_high_low_range() -> None:
    bars = _bars(100)
    prior_index = len(bars) - 1 - 26
    prior = bars[prior_index]
    bars[prior_index] = PriceBar(
        open_time_utc=prior.open_time_utc,
        open=prior.open,
        high=Decimal("111"),
        low=prior.low,
        close=prior.close,
    )
    result = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )

    # Current close is above the prior close but remains inside that bar's range.
    # A close-only comparison would incorrectly call this bullish.
    assert bars[-1].close > bars[prior_index].close
    assert bars[-1].close < bars[prior_index].high
    assert result.values["ichimoku_chikou_state"] == "neutral"


def test_ichimoku_visible_cloud_is_independent_of_bars_after_its_source_index() -> None:
    bars = _bars(100)
    baseline = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )
    source_index = len(bars) - 1 - 26
    for index in range(source_index + 1, len(bars)):
        bar = bars[index]
        bars[index] = PriceBar(
            open_time_utc=bar.open_time_utc,
            open=bar.open,
            high=bar.high + Decimal("50"),
            low=bar.low - Decimal("50"),
            close=bar.close,
        )
    changed_future = calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )

    assert (
        changed_future.values["ichimoku_senkou_span_a_visible"]
        == baseline.values["ichimoku_senkou_span_a_visible"]
    )
    assert (
        changed_future.values["ichimoku_senkou_span_b_visible"]
        == baseline.values["ichimoku_senkou_span_b_visible"]
    )


def test_macd_and_signal_match_reference_ema_calculation_for_warmup_and_long_histories() -> None:
    for count in (26, 33, 34, 35, 52, 120):
        start = datetime(2026, 12, 20, tzinfo=UTC)
        closes = [
            Decimal("100") + Decimal((index * 7) % 23) / Decimal("100") for index in range(count)
        ]
        bars = [
            PriceBar(
                open_time_utc=start + timedelta(minutes=5 * index),
                open=close,
                high=close + Decimal("1"),
                low=close - Decimal("1"),
                close=close,
            )
            for index, close in enumerate(closes)
        ]
        result = calculate_features(
            instrument="EURUSD",
            timeframe=Timeframe.M5,
            bars=bars,
            as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
        )
        fast = _ema(closes, 12)
        slow = _ema(closes, 26)
        expected_macd = fast - slow if fast is not None and slow is not None else None
        macd_history = []
        for end in range(26, len(closes) + 1):
            fast_prefix = _ema(closes[:end], 12)
            slow_prefix = _ema(closes[:end], 26)
            assert fast_prefix is not None and slow_prefix is not None
            macd_history.append(fast_prefix - slow_prefix)
        expected_signal = _ema(macd_history, 9) if len(macd_history) >= 9 else None

        assert result.values["macd"] == expected_macd
        assert result.values["macd_signal"] == expected_signal


def test_macd_does_not_recalculate_ema_for_every_history_prefix(monkeypatch) -> None:
    import app.agents.agent_02_quant_analysis.indicators as indicators

    bars = _bars(500)
    original_ema = indicators._ema
    calls = 0

    def counted_ema(values, period):
        nonlocal calls
        calls += 1
        return original_ema(values, period)

    monkeypatch.setattr(indicators, "_ema", counted_ema)
    calculate_features(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        bars=bars,
        as_of_utc=bars[-1].open_time_utc + timedelta(minutes=5),
    )

    # EMA12 and EMA26 are computed once for their output fields. MACD's
    # incremental calculation must not call _ema on every historical prefix.
    assert calls == 2
