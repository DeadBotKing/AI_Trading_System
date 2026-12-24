"""Fail-closed multi-timeframe decision engine for Agent 6.

The engine emits an analytical proposal only. It never creates price levels,
risk approvals, MT5 requests, or executable orders.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from app.agents.agent_05_forecasting.baseline import ForecastDirection, ForecastResult
from app.domain.enums import DecisionAction

REQUIRED_TIMEFRAMES = ("M5", "M15", "H1")
DECISION_VERSION = "multi-timeframe-consensus-v3"


@dataclass(frozen=True, slots=True)
class DecisionResult:
    """Non-executable decision assessment with explicit provenance."""

    instrument: str
    as_of_utc: datetime | None
    action: DecisionAction
    reason_codes: tuple[str, ...]
    supporting_timeframes: tuple[str, ...]
    opposing_timeframes: tuple[str, ...]
    neutral_timeframes: tuple[str, ...]
    up_timeframes: tuple[str, ...]
    down_timeframes: tuple[str, ...]
    neutral_count: int
    decision_version: str = DECISION_VERSION


def _no_trade(
    instrument: str,
    reason: str,
    as_of_utc: datetime | None = None,
) -> DecisionResult:
    return DecisionResult(
        instrument=instrument,
        as_of_utc=as_of_utc,
        action=DecisionAction.NO_TRADE,
        reason_codes=(reason,),
        supporting_timeframes=(),
        opposing_timeframes=(),
        neutral_timeframes=(),
        up_timeframes=(),
        down_timeframes=(),
        neutral_count=0,
    )


def decide(forecasts: Sequence[ForecastResult]) -> DecisionResult:
    """Combine exactly M5/M15/H1 forecasts using conservative consensus.

    BUY/SELL require two aligned timeframes and zero opposing timeframes.
    One directional timeframe without confirmation produces HOLD. Conflicting,
    incomplete, stale or insufficient inputs fail closed to NO_TRADE.
    """
    if not forecasts:
        return _no_trade("", "no_forecasts")

    instruments = {item.instrument for item in forecasts}
    if len(instruments) != 1:
        return _no_trade("", "instrument_mismatch")
    instrument = forecasts[0].instrument
    if not instrument.strip():
        return _no_trade(instrument, "invalid_instrument")

    timeframe_names = [item.timeframe for item in forecasts]
    if len(timeframe_names) != len(set(timeframe_names)):
        return _no_trade(instrument, "duplicate_timeframe")
    if set(timeframe_names) != set(REQUIRED_TIMEFRAMES):
        return _no_trade(instrument, "missing_or_unexpected_timeframe")

    timestamps = {item.as_of_utc for item in forecasts}
    if len(timestamps) != 1:
        return _no_trade(instrument, "as_of_timestamp_mismatch")
    as_of_utc = forecasts[0].as_of_utc
    if any(
        item.as_of_utc.tzinfo is None or item.as_of_utc.utcoffset() != UTC.utcoffset(item.as_of_utc)
        for item in forecasts
    ):
        return _no_trade(instrument, "invalid_as_of_timestamp")
    if any(not isinstance(item.direction, ForecastDirection) for item in forecasts):
        return _no_trade(instrument, "invalid_forecast_direction")
    feature_versions = {item.source_feature_version for item in forecasts}
    feature_version = next(iter(feature_versions)) if len(feature_versions) == 1 else None
    if not isinstance(feature_version, str) or not feature_version.strip():
        return _no_trade(instrument, "feature_version_mismatch")
    if any(
        not isinstance(item.confidence_score, Decimal)
        or not item.confidence_score.is_finite()
        or not Decimal(0) <= item.confidence_score <= Decimal(1)
        for item in forecasts
    ):
        return _no_trade(instrument, "invalid_forecast_confidence")
    if any(
        item.direction in (ForecastDirection.UP, ForecastDirection.DOWN) and item.warnings
        for item in forecasts
    ):
        return _no_trade(instrument, "directional_forecast_has_warnings")

    ordered = {item.timeframe: item for item in forecasts}
    if any(item.direction is ForecastDirection.INSUFFICIENT_DATA for item in forecasts):
        return _no_trade(instrument, "insufficient_forecast_data", as_of_utc)

    up = tuple(
        timeframe
        for timeframe in REQUIRED_TIMEFRAMES
        if ordered[timeframe].direction is ForecastDirection.UP
    )
    down = tuple(
        timeframe
        for timeframe in REQUIRED_TIMEFRAMES
        if ordered[timeframe].direction is ForecastDirection.DOWN
    )
    neutral = tuple(
        timeframe
        for timeframe in REQUIRED_TIMEFRAMES
        if ordered[timeframe].direction is ForecastDirection.NEUTRAL
    )

    if len(up) >= 2 and not down:
        return DecisionResult(
            instrument=instrument,
            as_of_utc=as_of_utc,
            action=DecisionAction.BUY,
            reason_codes=("two_timeframes_bullish_no_bearish_conflict",),
            supporting_timeframes=up,
            opposing_timeframes=(),
            neutral_timeframes=neutral,
            up_timeframes=up,
            down_timeframes=down,
            neutral_count=len(neutral),
        )
    if len(down) >= 2 and not up:
        return DecisionResult(
            instrument=instrument,
            as_of_utc=as_of_utc,
            action=DecisionAction.SELL,
            reason_codes=("two_timeframes_bearish_no_bullish_conflict",),
            supporting_timeframes=down,
            opposing_timeframes=(),
            neutral_timeframes=neutral,
            up_timeframes=up,
            down_timeframes=down,
            neutral_count=len(neutral),
        )
    if up and down:
        return DecisionResult(
            instrument=instrument,
            as_of_utc=as_of_utc,
            action=DecisionAction.NO_TRADE,
            reason_codes=("conflicting_timeframe_directions",),
            supporting_timeframes=(),
            opposing_timeframes=up + down,
            neutral_timeframes=neutral,
            up_timeframes=up,
            down_timeframes=down,
            neutral_count=len(neutral),
        )

    reason = (
        "all_timeframes_neutral" if len(neutral) == 3 else "insufficient_directional_confirmation"
    )
    return DecisionResult(
        instrument=instrument,
        as_of_utc=as_of_utc,
        action=DecisionAction.HOLD,
        reason_codes=(reason,),
        supporting_timeframes=(),
        opposing_timeframes=(),
        neutral_timeframes=neutral,
        up_timeframes=up,
        down_timeframes=down,
        neutral_count=len(neutral),
    )
