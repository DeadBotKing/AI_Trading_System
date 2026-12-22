"""Deterministic, point-in-time technical feature calculations for Agent 2."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from statistics import pstdev

from app.domain.enums import Timeframe

FEATURE_VERSION = "quant-v3"
_ICHIMOKU_DISPLACEMENT = 26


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
    span_a_history: list[Decimal] = []
    span_b_history: list[Decimal] = []
    for end in range(52, len(bars) + 1):
        window = bars[end - 52 : end]
        tenkan_at_end = _ichimoku_midpoint(window, 9)
        kijun_at_end = _ichimoku_midpoint(window, 26)
        span_b_at_end = _ichimoku_midpoint(window, 52)
        if tenkan_at_end is not None and kijun_at_end is not None:
            span_a_history.append((tenkan_at_end + kijun_at_end) / Decimal(2))
        if span_b_at_end is not None:
            span_b_history.append(span_b_at_end)

    # A value calculated at bar i is plotted at i + 26. The cloud visible
    # at the current bar must therefore come from exactly 26 bars earlier.
    visible_history_length = _ICHIMOKU_DISPLACEMENT + 1
    span_a = (
        span_a_history[-visible_history_length]
        if len(span_a_history) >= visible_history_length
        else None
    )
    span_b = (
        span_b_history[-visible_history_length]
        if len(span_b_history) >= visible_history_length
        else None
    )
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
        historical_close = bars[-(_ICHIMOKU_DISPLACEMENT + 1)].close
        chikou_state = (
            "bullish"
            if close > historical_close
            else "bearish"
            if close < historical_close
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
    macd = ema12 - ema26 if ema12 is not None and ema26 is not None else None
    signal = None
    if len(closes) >= 34:
        macd_series: list[Decimal] = []
        for end in range(26, len(closes) + 1):
            fast = _ema(closes[:end], 12)
            slow = _ema(closes[:end], 26)
            if fast is not None and slow is not None:
                macd_series.append(fast - slow)
        signal = _ema(macd_series, 9)
    rsi14 = _rsi(closes)
    atr14 = None
    if len(ranges) >= 14:
        # Wilder's ATR: seed with the first 14-period simple average, then
        # recursively smooth each subsequent true range.
        atr14 = sum(ranges[:14], Decimal(0)) / Decimal(14)
        for true_range in ranges[14:]:
            atr14 = (atr14 * Decimal(13) + true_range) / Decimal(14)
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
        "bollinger_mid_20": bollinger_mid,
        "bollinger_upper_20": bollinger_upper,
        "bollinger_lower_20": bollinger_lower,
        "realized_volatility": volatility,
        "support_window": support,
        "resistance_window": resistance,
        "market_regime": regime,
        **_ichimoku_features(normalized),
    }
    missing = tuple(name for name, value in values.items() if value is None)
    warnings = ("INSUFFICIENT_WARMUP:" + ",".join(missing),) if missing else ()
    return QuantFeatureSet(
        instrument=instrument,
        timeframe=timeframe,
        as_of_utc=as_of_utc,
        feature_version=FEATURE_VERSION,
        sample_size=len(normalized),
        values=values,
        warnings=warnings,
    )
