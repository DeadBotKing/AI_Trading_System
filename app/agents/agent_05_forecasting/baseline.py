"""Extensible, transparent forecasting baseline for Agent 5.

This rules-based benchmark is not a trained ML model. It consumes point-in-time
features and exposes stable vote diagnostics for later ML/DL ensemble adapters.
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
    """Directional assessment; agreement score is not a probability."""

    instrument: str
    timeframe: str
    as_of_utc: datetime
    direction: ForecastDirection
    confidence_score: Decimal
    up_votes: int
    down_votes: int
    neutral_votes: int
    total_votes: int
    evidence: tuple[str, ...]
    warnings: tuple[str, ...]
    model_version: str
    source_feature_version: str


MODEL_VERSION = "forecast-rules-ichimoku-v3"
_MIN_SAMPLE_SIZE = 78
_TOTAL_VOTES = 4


def _insufficient(features: QuantFeatureSet, reasons: tuple[str, ...]) -> ForecastResult:
    return ForecastResult(
        instrument=features.instrument,
        timeframe=features.timeframe.value,
        as_of_utc=features.as_of_utc,
        direction=ForecastDirection.INSUFFICIENT_DATA,
        confidence_score=Decimal("0"),
        up_votes=0,
        down_votes=0,
        neutral_votes=0,
        total_votes=_TOTAL_VOTES,
        evidence=(),
        warnings=reasons,
        model_version=MODEL_VERSION,
        source_feature_version=features.feature_version,
    )


def forecast_direction(features: QuantFeatureSet) -> ForecastResult:
    """Vote across trend, MACD, RSI and Ichimoku cloud structure.

    Each component contributes exactly one UP, DOWN or NEUTRAL vote. A
    directional forecast requires at least three of four votes. The displayed
    agreement score is the winning vote share, not a calibrated probability.
    """
    values = features.values
    quality_status = values.get("data_quality_status")
    if isinstance(quality_status, str) and (
        "irregular_cadence_candidate" in quality_status or "stale_candidate" in quality_status
    ):
        return _insufficient(
            features,
            (f"market_data_quality_blocked:{quality_status}",),
        )
    required = (
        "market_regime",
        "macd",
        "macd_signal",
        "rsi_14",
        "ichimoku_price_vs_cloud",
        "ichimoku_cloud_bias",
        "ichimoku_tk_state",
        "ichimoku_chikou_state",
    )
    missing = tuple(name for name in required if values.get(name) is None)
    if features.sample_size < _MIN_SAMPLE_SIZE or missing or features.warnings:
        reasons: list[str] = []
        if features.sample_size < _MIN_SAMPLE_SIZE:
            reasons.append(f"sample_size_below_{_MIN_SAMPLE_SIZE}")
        if missing:
            reasons.append("missing_features:" + ",".join(missing))
        reasons.extend(features.warnings)
        return _insufficient(features, tuple(reasons))

    regime = values["market_regime"]
    macd = values["macd"]
    macd_signal = values["macd_signal"]
    rsi = values["rsi_14"]
    price_vs_cloud = values["ichimoku_price_vs_cloud"]
    cloud_bias = values["ichimoku_cloud_bias"]
    tk_state = values["ichimoku_tk_state"]
    chikou_state = values["ichimoku_chikou_state"]
    if (
        not isinstance(regime, str)
        or not isinstance(macd, Decimal)
        or not isinstance(macd_signal, Decimal)
        or not isinstance(rsi, Decimal)
        or not isinstance(price_vs_cloud, str)
        or not isinstance(cloud_bias, str)
        or not isinstance(tk_state, str)
        or not isinstance(chikou_state, str)
    ):
        return _insufficient(features, ("invalid_feature_types",))

    votes: list[tuple[str, ForecastDirection]] = []
    if regime == "uptrend":
        votes.append(("trend:uptrend", ForecastDirection.UP))
    elif regime == "downtrend":
        votes.append(("trend:downtrend", ForecastDirection.DOWN))
    else:
        votes.append(("trend:range_or_transition", ForecastDirection.NEUTRAL))

    if macd > macd_signal:
        votes.append(("momentum:macd_above_signal", ForecastDirection.UP))
    elif macd < macd_signal:
        votes.append(("momentum:macd_below_signal", ForecastDirection.DOWN))
    else:
        votes.append(("momentum:macd_neutral", ForecastDirection.NEUTRAL))

    if rsi >= Decimal("55"):
        votes.append(("rsi:bullish_momentum", ForecastDirection.UP))
    elif rsi <= Decimal("45"):
        votes.append(("rsi:bearish_momentum", ForecastDirection.DOWN))
    else:
        votes.append(("rsi:neutral_momentum", ForecastDirection.NEUTRAL))

    if (
        price_vs_cloud == "above"
        and cloud_bias == "bullish"
        and tk_state == "bullish"
        and chikou_state == "bullish"
    ):
        votes.append(("ichimoku:cloud_tk_and_chikou_bullish", ForecastDirection.UP))
    elif (
        price_vs_cloud == "below"
        and cloud_bias == "bearish"
        and tk_state == "bearish"
        and chikou_state == "bearish"
    ):
        votes.append(("ichimoku:cloud_tk_and_chikou_bearish", ForecastDirection.DOWN))
    else:
        votes.append(("ichimoku:cloud_or_tk_not_aligned", ForecastDirection.NEUTRAL))

    up_votes = sum(direction is ForecastDirection.UP for _, direction in votes)
    down_votes = sum(direction is ForecastDirection.DOWN for _, direction in votes)
    neutral_votes = sum(direction is ForecastDirection.NEUTRAL for _, direction in votes)

    if up_votes >= 3:
        direction = ForecastDirection.UP
        agreeing = up_votes
    elif down_votes >= 3:
        direction = ForecastDirection.DOWN
        agreeing = down_votes
    else:
        direction = ForecastDirection.NEUTRAL
        agreeing = max(up_votes, down_votes, neutral_votes)

    evidence = tuple(label for label, _ in votes)
    warnings = (
        ("no_three_of_four_directional_consensus",)
        if direction is ForecastDirection.NEUTRAL
        else ()
    )
    return ForecastResult(
        instrument=features.instrument,
        timeframe=features.timeframe.value,
        as_of_utc=features.as_of_utc,
        direction=direction,
        confidence_score=Decimal(agreeing) / Decimal(_TOTAL_VOTES),
        up_votes=up_votes,
        down_votes=down_votes,
        neutral_votes=neutral_votes,
        total_votes=_TOTAL_VOTES,
        evidence=evidence,
        warnings=warnings,
        model_version=MODEL_VERSION,
        source_feature_version=features.feature_version,
    )
