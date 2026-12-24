"""Deterministic log-return forecasting baseline for Agent 5.

The model is a transparent statistical benchmark, not a calibrated trading
probability. Its Gaussian interval assumption must be tested out of sample.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.agents.agent_02_quant_analysis.indicators import PriceBar
from app.domain.enums import Timeframe

MODEL_VERSION = "log-return-gaussian-baseline-v1"
_MIN_RETURN_OBSERVATIONS = 30
_Z_80 = Decimal("1.2815515655446004")
_Z_95 = Decimal("1.959963984540054")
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
class StatisticalForecast:
    """Point forecast and model-assumption intervals for one horizon."""

    instrument: str
    timeframe: str
    as_of_utc: datetime
    target_time_utc: datetime
    horizon_bars: int
    sample_size: int
    naive_price: Decimal
    drift_price: Decimal
    lower_80: Decimal
    upper_80: Decimal
    lower_95: Decimal
    upper_95: Decimal
    mean_log_return_per_bar: Decimal
    volatility_log_return_per_bar: Decimal
    model_version: str
    assumptions: tuple[str, ...]


class StatisticalForecaster:
    """Forecast from closed bars using a random-walk and drift benchmark."""

    def forecast(
        self,
        *,
        instrument: str,
        timeframe: Timeframe,
        bars: Sequence[PriceBar],
        as_of_utc: datetime,
        horizon_bars: int,
        data_quality_status: str | None = None,
    ) -> StatisticalForecast:
        if not instrument.strip():
            raise ValueError("instrument must not be empty")
        if as_of_utc.tzinfo is None or as_of_utc.utcoffset() != UTC.utcoffset(as_of_utc):
            raise ValueError("as_of_utc must be UTC-aware")
        if not 1 <= horizon_bars <= 1000:
            raise ValueError("horizon_bars must be between 1 and 1000")
        if data_quality_status is not None and (
            "irregular_cadence_candidate" in data_quality_status
            or "stale_candidate" in data_quality_status
        ):
            raise ValueError(
                "irregular or stale market data prevents statistical forecasting"
            )
        if len(bars) < _MIN_RETURN_OBSERVATIONS + 1:
            raise ValueError(f"at least {_MIN_RETURN_OBSERVATIONS + 1} closed bars are required")

        interval = _TIMEFRAME_INTERVALS[timeframe]
        previous_time: datetime | None = None
        closes: list[Decimal] = []
        for bar in bars:
            if bar.open_time_utc.tzinfo is None or (
                bar.open_time_utc.utcoffset() != UTC.utcoffset(bar.open_time_utc)
            ):
                raise ValueError("bar timestamps must be UTC-aware")
            if previous_time is not None and bar.open_time_utc <= previous_time:
                raise ValueError("bars must be strictly chronological without duplicates")
            if bar.open_time_utc + interval > as_of_utc:
                raise ValueError("forming or future bars are not permitted")
            if not all(
                value.is_finite() and value > 0
                for value in (bar.open, bar.high, bar.low, bar.close)
            ):
                raise ValueError("OHLC values must be finite and positive")
            if bar.high < max(bar.open, bar.close, bar.low):
                raise ValueError("bar high is inconsistent with OHLC values")
            if bar.low > min(bar.open, bar.close, bar.high):
                raise ValueError("bar low is inconsistent with OHLC values")
            closes.append(bar.close)
            previous_time = bar.open_time_utc

        log_returns = [(right / left).ln() for left, right in zip(closes, closes[1:], strict=False)]
        observations = len(log_returns)
        mean_return = sum(log_returns, Decimal(0)) / Decimal(observations)
        squared_deviations = [(value - mean_return) ** 2 for value in log_returns]
        variance = sum(squared_deviations, Decimal(0)) / Decimal(observations - 1)
        volatility = variance.sqrt()
        horizon = Decimal(horizon_bars)
        horizon_scale = horizon.sqrt()
        expected_log_return = mean_return * horizon
        last_close = closes[-1]
        drift_price = last_close * expected_log_return.exp()

        def price_at(z_score: Decimal, direction: int) -> Decimal:
            exponent = expected_log_return + (
                Decimal(direction) * z_score * volatility * horizon_scale
            )
            return last_close * exponent.exp()

        last_open_time = bars[-1].open_time_utc
        target_time = last_open_time + interval * (horizon_bars + 1)
        return StatisticalForecast(
            instrument=instrument,
            timeframe=timeframe.value,
            as_of_utc=as_of_utc,
            target_time_utc=target_time,
            horizon_bars=horizon_bars,
            sample_size=observations,
            naive_price=last_close,
            drift_price=drift_price,
            lower_80=price_at(_Z_80, -1),
            upper_80=price_at(_Z_80, 1),
            lower_95=price_at(_Z_95, -1),
            upper_95=price_at(_Z_95, 1),
            mean_log_return_per_bar=mean_return,
            volatility_log_return_per_bar=volatility,
            model_version=MODEL_VERSION,
            assumptions=(
                "log returns are treated as independent and identically distributed",
                "prediction intervals use a Gaussian approximation",
                "intervals are not calibrated confidence guarantees",
                "the naive random-walk price is reported as a benchmark",
                f"market data quality status: {data_quality_status or 'not supplied'}",
                "unclassified gaps are not assumed to be market closures",
            ),
        )
