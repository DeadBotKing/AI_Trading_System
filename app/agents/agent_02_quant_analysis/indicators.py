"""Deterministic, point-in-time technical feature calculations for Agent 2."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from statistics import pstdev

from app.domain.enums import Timeframe

FEATURE_VERSION = "quant-v5"
_ICHIMOKU_DISPLACEMENT = 26
_TIMEFRAME_INTERVALS = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(days=7),
}


@dataclass(frozen=True, slots=True)
class PriceBar:
    """A closed OHLC bar already filtered to the caller's as-of boundary."""

    open_time_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True, slots=True)
class QuantFeatureSet:
    instrument: str
    timeframe: Timeframe
    as_of_utc: datetime
    feature_version: str
    sample_size: int
    values: dict[str, Decimal | str | None]
    warnings: tuple[str, ...]


def _decimal(value: Decimal | int | float | str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("price values must be numeric") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError("price values must be finite and positive")
    return result


def _sma(values: Sequence[Decimal], period: int) -> Decimal | None:
    if len(values) < period:
        return None
    return sum(values[-period:]) / Decimal(period)


def _ema(values: Sequence[Decimal], period: int) -> Decimal | None:
    if len(values) < period:
        return None
    alpha = Decimal(2) / Decimal(period + 1)
    result = sum(values[:period]) / Decimal(period)
    for value in values[period:]:
        result = alpha * value + (Decimal(1) - alpha) * result
    return result


def _macd_and_signal(values: Sequence[Decimal]) -> tuple[Decimal | None, Decimal | None]:
    """Calculate MACD and its signal line in one linear pass.

    EMA seeds match _ema(): each EMA starts from the simple average of its
    initial period, then applies the standard recursive smoothing. Keeping
    only the nine MACD values needed to seed the signal line avoids repeated
    prefix calculations, which would be quadratic on large broker histories.
    """
    fast_period = 12
    slow_period = 26
    signal_period = 9
    if len(values) < slow_period:
        return None, None

    fast_alpha = Decimal(2) / Decimal(fast_period + 1)
    slow_alpha = Decimal(2) / Decimal(slow_period + 1)
    signal_alpha = Decimal(2) / Decimal(signal_period + 1)
    fast: Decimal | None = None
    slow: Decimal | None = None
    signal: Decimal | None = None
    signal_seed: list[Decimal] = []

    for index, value in enumerate(values):
        if index + 1 == fast_period:
            fast = sum(values[:fast_period], Decimal(0)) / Decimal(fast_period)
        elif fast is not None:
            fast = fast_alpha * value + (Decimal(1) - fast_alpha) * fast

        if index + 1 == slow_period:
            slow = sum(values[:slow_period], Decimal(0)) / Decimal(slow_period)
        elif slow is not None:
            slow = slow_alpha * value + (Decimal(1) - slow_alpha) * slow

        if fast is None or slow is None:
            continue
        macd_value = fast - slow
        if signal is None:
            signal_seed.append(macd_value)
            if len(signal_seed) == signal_period:
                signal = sum(signal_seed, Decimal(0)) / Decimal(signal_period)
        else:
            signal = signal_alpha * macd_value + (Decimal(1) - signal_alpha) * signal

    if fast is None or slow is None:
        return None, None
    return fast - slow, signal


def _rsi(values: Sequence[Decimal], period: int = 14) -> Decimal | None:
    if len(values) <= period:
        return None
    changes = [right - left for left, right in zip(values, values[1:], strict=False)]
    gains = [max(change, Decimal(0)) for change in changes]
    losses = [max(-change, Decimal(0)) for change in changes]
    avg_gain = sum(gains[:period]) / Decimal(period)
    avg_loss = sum(losses[:period]) / Decimal(period)
    for gain, loss in zip(gains[period:], losses[period:], strict=True):
        avg_gain = (avg_gain * Decimal(period - 1) + gain) / Decimal(period)
        avg_loss = (avg_loss * Decimal(period - 1) + loss) / Decimal(period)
    if avg_loss == 0:
        return Decimal(100) if avg_gain > 0 else Decimal(50)
    relative_strength = avg_gain / avg_loss
    return Decimal(100) - Decimal(100) / (Decimal(1) + relative_strength)


def _true_ranges(bars: Sequence[PriceBar]) -> list[Decimal]:
    result: list[Decimal] = []
    previous_close: Decimal | None = None
    for bar in bars:
        candidates = [bar.high - bar.low]
        if previous_close is not None:
            candidates.extend((abs(bar.high - previous_close), abs(bar.low - previous_close)))
        result.append(max(candidates))
        previous_close = bar.close
    return result


def _wilder_adx(
    bars: Sequence[PriceBar], period: int = 14
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Calculate ADX and directional indicators with Wilder smoothing."""
    if len(bars) < period + 1:
        return None, None, None

    true_ranges = _true_ranges(bars)[1:]
    positive_dm: list[Decimal] = []
    negative_dm: list[Decimal] = []
    for previous, current in zip(bars, bars[1:], strict=False):
        upward_move = current.high - previous.high
        downward_move = previous.low - current.low
        positive_dm.append(
            upward_move if upward_move > downward_move and upward_move > 0 else Decimal(0)
        )
        negative_dm.append(
            downward_move if downward_move > upward_move and downward_move > 0 else Decimal(0)
        )

    if len(true_ranges) < period:
        return None, None, None

    smoothed_tr = sum(true_ranges[:period], Decimal(0))
    smoothed_positive = sum(positive_dm[:period], Decimal(0))
    smoothed_negative = sum(negative_dm[:period], Decimal(0))

    def directional_values() -> tuple[Decimal, Decimal, Decimal]:
        if smoothed_tr == 0:
            return Decimal(0), Decimal(0), Decimal(0)
        plus_di = Decimal(100) * smoothed_positive / smoothed_tr
        minus_di = Decimal(100) * smoothed_negative / smoothed_tr
        denominator = plus_di + minus_di
        dx = Decimal(100) * abs(plus_di - minus_di) / denominator if denominator > 0 else Decimal(0)
        return dx, plus_di, minus_di

    first_dx, plus_di, minus_di = directional_values()
    dx_values = [first_dx]
    for index in range(period, len(true_ranges)):
        smoothed_tr = smoothed_tr - smoothed_tr / Decimal(period) + true_ranges[index]
        smoothed_positive = (
            smoothed_positive - smoothed_positive / Decimal(period) + positive_dm[index]
        )
        smoothed_negative = (
            smoothed_negative - smoothed_negative / Decimal(period) + negative_dm[index]
        )
        dx, plus_di, minus_di = directional_values()
        dx_values.append(dx)

    if len(dx_values) < period:
        return None, plus_di, minus_di

    adx = sum(dx_values[:period], Decimal(0)) / Decimal(period)
    for dx in dx_values[period:]:
        adx = (adx * Decimal(period - 1) + dx) / Decimal(period)
    return adx, plus_di, minus_di


def _confirmed_swings(
    bars: Sequence[PriceBar], *, left: int = 2, right: int = 2
) -> tuple[list[tuple[int, Decimal]], list[tuple[int, Decimal]]]:
    """Find strict local pivots only after all right-side confirmation bars close."""
    swing_highs: list[tuple[int, Decimal]] = []
    swing_lows: list[tuple[int, Decimal]] = []
    for index in range(left, len(bars) - right):
        high = bars[index].high
        low = bars[index].low
        left_window = bars[index - left : index]
        right_window = bars[index + 1 : index + right + 1]
        if all(high > bar.high for bar in (*left_window, *right_window)):
            swing_highs.append((index, high))
        if all(low < bar.low for bar in (*left_window, *right_window)):
            swing_lows.append((index, low))
    return swing_highs, swing_lows


def _market_structure_features(
    bars: Sequence[PriceBar],
) -> dict[str, Decimal | str | None]:
    swing_highs, swing_lows = _confirmed_swings(bars)
    latest_high = swing_highs[-1][1] if swing_highs else None
    previous_high = swing_highs[-2][1] if len(swing_highs) >= 2 else None
    latest_low = swing_lows[-1][1] if swing_lows else None
    previous_low = swing_lows[-2][1] if len(swing_lows) >= 2 else None

    structure: str | None = None
    if (
        latest_high is not None
        and previous_high is not None
        and latest_low is not None
        and previous_low is not None
    ):
        higher_high = latest_high > previous_high
        lower_high = latest_high < previous_high
        higher_low = latest_low > previous_low
        lower_low = latest_low < previous_low
        if higher_high and higher_low:
            structure = "bullish"
        elif lower_high and lower_low:
            structure = "bearish"
        elif higher_high and lower_low:
            structure = "expanding"
        elif lower_high and higher_low:
            structure = "contracting"
        else:
            structure = "mixed"

    breakout_state = "insufficient_history"
    if latest_high is not None or latest_low is not None:
        breakout_state = "none"
        previous_close = bars[-2].close
        current = bars[-1]
        if (
            latest_high is not None
            and current.high > latest_high
            and current.close <= latest_high
            and previous_close <= latest_high
        ):
            breakout_state = "bullish_fakeout_candidate"
        elif (
            latest_low is not None
            and current.low < latest_low
            and current.close >= latest_low
            and previous_close >= latest_low
        ):
            breakout_state = "bearish_fakeout_candidate"
        elif (
            latest_high is not None
            and previous_close <= latest_high
            and current.close > latest_high
        ):
            breakout_state = "bullish_breakout"
        elif latest_low is not None and previous_close >= latest_low and current.close < latest_low:
            breakout_state = "bearish_breakout"

    return {
        "swing_high_latest": latest_high,
        "swing_high_previous": previous_high,
        "swing_low_latest": latest_low,
        "swing_low_previous": previous_low,
        "market_structure": structure,
        "breakout_state": breakout_state,
    }


def _ichimoku_midpoint(bars: Sequence[PriceBar], period: int) -> Decimal | None:
    if len(bars) < period:
        return None
    window = bars[-period:]
    highest = max(bar.high for bar in window)
    lowest = min(bar.low for bar in window)
    return (highest + lowest) / Decimal(2)


def _ichimoku_features(
    bars: Sequence[PriceBar],
) -> dict[str, Decimal | str | None]:
    """Return current Tenkan/Kijun and the cloud visible at the current bar.

    Senkou values are displaced 26 bars forward on a chart. To compare the
    current close with the cloud visible now, use values calculated 26 bars
    earlier. No future bar or forward-filled value is accessed.
    """
    tenkan = _ichimoku_midpoint(bars, 9)
    kijun = _ichimoku_midpoint(bars, 26)
    # A value calculated at bar i is plotted at i + 26. The cloud visible
       # at the current bar therefore comes from index len(bars) - 27. Only the
    # 52-bar source window ending at that index is required; retaining and
    # rebuilding the full displaced history wastes memory on long histories.
    span_a: Decimal | None = None
    span_b: Decimal | None = None
    if len(bars) >= 52 + _ICHIMOKU_DISPLACEMENT:
        source_end = len(bars) - _ICHIMOKU_DISPLACEMENT
        source_window = bars[source_end - 52 : source_end]
        tenkan_at_source = _ichimoku_midpoint(source_window, 9)
        kijun_at_source = _ichimoku_midpoint(source_window, 26)
        span_b = _ichimoku_midpoint(source_window, 52)
        if tenkan_at_source is not None and kijun_at_source is not None:
            span_a = (tenkan_at_source + kijun_at_source) / Decimal(2)
    close = bars[-1].close
    cloud_top = max(span_a, span_b) if span_a is not None and span_b is not None else None
    cloud_bottom = min(span_a, span_b) if span_a is not None and span_b is not None else None

    price_vs_cloud: str | None = None
    if cloud_top is not None and cloud_bottom is not None:
        if close > cloud_top:
            price_vs_cloud = "above"
        elif close < cloud_bottom:
            price_vs_cloud = "below"
        else:
            price_vs_cloud = "inside"

    cloud_bias: str | None = None
    if span_a is not None and span_b is not None:
        cloud_bias = "bullish" if span_a > span_b else "bearish" if span_a < span_b else "flat"

    tk_state: str | None = None
    if tenkan is not None and kijun is not None:
        tk_state = "bullish" if tenkan > kijun else "bearish" if tenkan < kijun else "neutral"

    chikou_state: str | None = None
    if len(bars) > _ICHIMOKU_DISPLACEMENT:
        historical_bar = bars[-(_ICHIMOKU_DISPLACEMENT + 1)]
        chikou_state = (
            "bullish"
            if close > historical_bar.high
            else "bearish"
            if close < historical_bar.low
            else "neutral"
        )

    return {
        "ichimoku_tenkan_sen": tenkan,
        "ichimoku_kijun_sen": kijun,
        "ichimoku_senkou_span_a_visible": span_a,
        "ichimoku_senkou_span_b_visible": span_b,
        "ichimoku_cloud_top": cloud_top,
        "ichimoku_cloud_bottom": cloud_bottom,
        "ichimoku_price_vs_cloud": price_vs_cloud,
        "ichimoku_cloud_bias": cloud_bias,
        "ichimoku_tk_state": tk_state,
        "ichimoku_chikou_state": chikou_state,
    }


def calculate_features(
    *,
    instrument: str,
    timeframe: Timeframe,
    bars: Sequence[PriceBar],
    as_of_utc: datetime,
    support_resistance_window: int = 20,
) -> QuantFeatureSet:
    """Calculate indicators using only the supplied chronological closed bars.

    The caller must obtain bars from PointInTimeDataService and exclude the
    currently forming candle. Ichimoku's visible cloud is shifted correctly
    using historical values; incomplete warm-up returns null values.
    """
    if not instrument.strip():
        raise ValueError("instrument must not be empty")
    if support_resistance_window < 2:
        raise ValueError("support_resistance_window must be at least 2")
    if len(bars) < 2:
        raise ValueError("at least two bars are required")
    if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
        raise ValueError("as_of_utc must be UTC-aware")
    times = [bar.open_time_utc for bar in bars]
    if times != sorted(times) or len(times) != len(set(times)):
        raise ValueError("bars must be strictly chronological without duplicates")
    if any(
        timestamp.tzinfo is None or timestamp.utcoffset() != UTC.utcoffset(timestamp)
        for timestamp in times
    ):
        raise ValueError("bar timestamps must be UTC-aware")
    if any(timestamp > as_of_utc for timestamp in times):
        raise ValueError("future bars are not visible at the requested as-of time")
    interval = _TIMEFRAME_INTERVALS[timeframe]
    if any(timestamp + interval > as_of_utc for timestamp in times):
        raise ValueError("forming bars are not visible at the requested as-of time")

    normalized: list[PriceBar] = []
    for bar in bars:
        open_price, high, low, close = (
            _decimal(bar.open),
            _decimal(bar.high),
            _decimal(bar.low),
            _decimal(bar.close),
        )
        if high < max(open_price, close, low) or low > min(open_price, close, high):
            raise ValueError("invalid OHLC bar")
        normalized.append(PriceBar(bar.open_time_utc, open_price, high, low, close))

    closes = [bar.close for bar in normalized]
    ranges = _true_ranges(normalized)
    returns = [
        float((right / left) - Decimal(1)) for left, right in zip(closes, closes[1:], strict=False)
    ]
    volatility = Decimal(str(pstdev(returns))) if len(returns) >= 2 else None
    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)
    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    macd, signal = _macd_and_signal(closes)
    rsi14 = _rsi(closes)
    atr14 = None
    if len(ranges) >= 14:
        # Wilder's ATR: seed with the first 14-period simple average, then
        # recursively smooth each subsequent true range.
        atr14 = sum(ranges[:14], Decimal(0)) / Decimal(14)
        for true_range in ranges[14:]:
            atr14 = (atr14 * Decimal(13) + true_range) / Decimal(14)
    adx14, plus_di14, minus_di14 = _wilder_adx(normalized)
    bollinger_mid = _sma(closes, 20)
    bollinger_upper = None
    bollinger_lower = None
    if len(closes) >= 20 and bollinger_mid is not None:
        deviation = Decimal(str(pstdev([float(value) for value in closes[-20:]])))
        band = deviation * Decimal(2)
        bollinger_upper = bollinger_mid + band
        bollinger_lower = bollinger_mid - band

    window = normalized[-support_resistance_window:]
    support = min(bar.low for bar in window)
    resistance = max(bar.high for bar in window)
    regime = "unknown"
    if sma20 is not None and sma50 is not None:
        if closes[-1] > sma20 > sma50:
            regime = "uptrend"
        elif closes[-1] < sma20 < sma50:
            regime = "downtrend"
        else:
            regime = "range_or_transition"

    swing_features = _market_structure_features(normalized)
    interval_seconds = Decimal(str(interval.total_seconds()))
    gap_count = 0
    irregular_interval_count = 0
    for previous_time, current_time in zip(times, times[1:], strict=False):
        delta_seconds = Decimal(str((current_time - previous_time).total_seconds()))
        if delta_seconds > interval_seconds:
            gap_count += max(1, int(delta_seconds // interval_seconds) - 1)
        if delta_seconds < interval_seconds or delta_seconds % interval_seconds != 0:
            irregular_interval_count += 1
    last_closed_at = times[-1] + interval
    last_bar_age_seconds = max(
        Decimal(0), Decimal(str((as_of_utc - last_closed_at).total_seconds()))
    )
    stale_bar = last_bar_age_seconds > interval_seconds * Decimal(3)
    quality_states = []
    if gap_count:
        quality_states.append("gap_candidate")
    if irregular_interval_count:
        quality_states.append("irregular_cadence_candidate")
    if stale_bar:
        quality_states.append("stale_candidate")
    data_quality_status = "+".join(quality_states) if quality_states else "clean"

    values: dict[str, Decimal | str | None] = {
        "last_close": closes[-1],
        "sma_20": sma20,
        "sma_50": sma50,
        "ema_12": ema12,
        "ema_26": ema26,
        "macd": macd,
        "macd_signal": signal,
        "rsi_14": rsi14,
        "atr_14": atr14,
        "adx_14": adx14,
        "plus_di_14": plus_di14,
        "minus_di_14": minus_di14,
        "bar_gap_count": Decimal(gap_count),
        "irregular_interval_count": Decimal(irregular_interval_count),
        "last_bar_age_seconds": last_bar_age_seconds,
        "data_quality_status": data_quality_status,
        "bollinger_mid_20": bollinger_mid,
        "bollinger_upper_20": bollinger_upper,
        "bollinger_lower_20": bollinger_lower,
        "realized_volatility": volatility,
        "support_window": support,
        "resistance_window": resistance,
        "market_regime": regime,
        **_ichimoku_features(normalized),
        **swing_features,
    }
    warmup_fields = (
        "sma_20",
        "sma_50",
        "ema_12",
        "ema_26",
        "macd",
        "macd_signal",
        "rsi_14",
        "atr_14",
        "adx_14",
        "bollinger_mid_20",
        "bollinger_upper_20",
        "bollinger_lower_20",
        "ichimoku_tenkan_sen",
        "ichimoku_kijun_sen",
        "ichimoku_senkou_span_a_visible",
        "ichimoku_senkou_span_b_visible",
    )
    missing = tuple(name for name in warmup_fields if values[name] is None)
    warnings_list: list[str] = []
    if missing:
        warnings_list.append("INSUFFICIENT_WARMUP:" + ",".join(missing))
    if stale_bar:
        warnings_list.append(
            "STALE_LAST_BAR_CANDIDATE:"
            f"{last_bar_age_seconds} seconds since the latest closed bar; "
            "market-session closures are not classified"
        )
    warnings = tuple(warnings_list)
    return QuantFeatureSet(
        instrument=instrument,
        timeframe=timeframe,
        as_of_utc=as_of_utc,
        feature_version=FEATURE_VERSION,
        sample_size=len(normalized),
        values=values,
        warnings=warnings,
    )
