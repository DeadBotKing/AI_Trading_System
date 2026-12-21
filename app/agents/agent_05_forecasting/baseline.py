"""Deterministic baseline market-direction assessment for Agent 5.

This is a transparent rules-based baseline, not a trained or calibrated ML model.
It consumes only a point-in-time QuantFeatureSet produced by Agent 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet


class ForecastDirection(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    NEUTRAL = "NEUTRAL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True, slots=True)
class ForecastResult:
    """Directional assessment; confidence is rule agreement, not probability."""

    instrument: str
    timeframe: str
    as_of_utc: datetime
    direction: ForecastDirection
    confidence_score: Decimal
    evidence: tuple[str, ...]
    warnings: tuple[str, ...]
    model_version: str
    source_feature_version: str


MODEL_VERSION = "forecast-rules-v1"
_MIN_SAMPLE_SIZE = 50


def forecast_direction(features: QuantFeatureSet) -> ForecastResult:
    """Assess direction from trend, MACD momentum, and RSI regime.

    A directional result requires at least two agreeing non-neutral signals.
    Missing warm-up data or a small sample fails closed to INSUFFICIENT_DATA.
    The score is the fraction of directional votes agreeing with the result;
    it is not a calibrated probability of future price movement.
    """
    values = features.values
    required = ("market_regime", "macd", "macd_signal", "rsi_14")
    missing = tuple(name for name in required if values.get(name) is None)
    if features.sample_size < _MIN_SAMPLE_SIZE or missing or features.warnings:
        reasons = []
        if features.sample_size < _MIN_SAMPLE_SIZE:
            reasons.append(f"sample_size_below_{_MIN_SAMPLE_SIZE}")
        if missing:
            reasons.append("missing_features:" + ",".join(missing))
        if features.warnings:
            reasons.extend(features.warnings)
        return ForecastResult(
            instrument=features.instrument,
            timeframe=features.timeframe.value,
            as_of_utc=features.as_of_utc,
            direction=ForecastDirection.INSUFFICIENT_DATA,
            confidence_score=Decimal("0"),
            evidence=(),
            warnings=tuple(reasons),
            model_version=MODEL_VERSION,
            source_feature_version=features.feature_version,
        )

    regime = values["market_regime"]
    macd = values["macd"]
    macd_signal = values["macd_signal"]
    rsi = values["rsi_14"]
    if (
        not isinstance(regime, str)
        or not isinstance(macd, Decimal)
        or not isinstance(macd_signal, Decimal)
        or not isinstance(rsi, Decimal)
    ):
        return ForecastResult(
            instrument=features.instrument,
            timeframe=features.timeframe.value,
            as_of_utc=features.as_of_utc,
            direction=ForecastDirection.INSUFFICIENT_DATA,
            confidence_score=Decimal("0"),
            evidence=(),
            warnings=("invalid_feature_types",),
            model_version=MODEL_VERSION,
            source_feature_version=features.feature_version,
        )

    votes: list[tuple[str, ForecastDirection]] = []
    if regime == "uptrend":
        votes.append(("trend:uptrend", ForecastDirection.UP))
    elif regime == "downtrend":
        votes.append(("trend:downtrend", ForecastDirection.DOWN))

    if macd > macd_signal:
        votes.append(("momentum:macd_above_signal", ForecastDirection.UP))
    elif macd < macd_signal:
        votes.append(("momentum:macd_below_signal", ForecastDirection.DOWN))

    if rsi >= Decimal("55"):
        votes.append(("rsi:bullish_momentum", ForecastDirection.UP))
    elif rsi <= Decimal("45"):
        votes.append(("rsi:bearish_momentum", ForecastDirection.DOWN))

    up_votes = sum(direction is ForecastDirection.UP for _, direction in votes)
    down_votes = sum(direction is ForecastDirection.DOWN for _, direction in votes)
    if up_votes >= 2 and up_votes > down_votes:
        direction = ForecastDirection.UP
        agreeing = up_votes
    elif down_votes >= 2 and down_votes > up_votes:
        direction = ForecastDirection.DOWN
        agreeing = down_votes
    else:
        direction = ForecastDirection.NEUTRAL
        agreeing = max(up_votes, down_votes)

    confidence = Decimal(agreeing) / Decimal(len(votes)) if votes else Decimal("0")
    evidence = tuple(
        label
        for label, vote in votes
        if direction is ForecastDirection.NEUTRAL or vote is direction
    )
    warnings = (
        ("signals_conflict_or_no_directional_consensus",)
        if direction is ForecastDirection.NEUTRAL
        else ()
    )
    return ForecastResult(
        instrument=features.instrument,
        timeframe=features.timeframe.value,
        as_of_utc=features.as_of_utc,
        direction=direction,
        confidence_score=confidence,
        evidence=evidence,
        warnings=warnings,
        model_version=MODEL_VERSION,
        source_feature_version=features.feature_version,
    )
