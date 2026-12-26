"""Unit tests for Agent 6's fail-closed multi-timeframe decision engine."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from app.agents.agent_05_forecasting.baseline import ForecastDirection, ForecastResult
from app.agents.agent_06_decision.engine import decide
from app.domain.enums import DecisionAction

AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _forecast(timeframe: str, direction: ForecastDirection) -> ForecastResult:
    return ForecastResult(
        instrument="EURUSD",
        timeframe=timeframe,
        as_of_utc=AS_OF,
        direction=direction,
        confidence_score=Decimal("0.75"),
        up_votes=3 if direction is ForecastDirection.UP else 0,
        down_votes=3 if direction is ForecastDirection.DOWN else 0,
        neutral_votes=1 if direction is ForecastDirection.NEUTRAL else 0,
        total_votes=4,
        evidence=("test-fixture",),
        warnings=(),
        model_version="test",
        source_feature_version="test",
    )


def _set(
    m5: ForecastDirection,
    m15: ForecastDirection,
    h1: ForecastDirection,
) -> list[ForecastResult]:
    return [
        _forecast("M5", m5),
        _forecast("M15", m15),
        _forecast("H1", h1),
    ]


def test_agent_6_buys_with_two_bullish_timeframes_and_no_opposition() -> None:
    result = decide(_set(ForecastDirection.UP, ForecastDirection.UP, ForecastDirection.NEUTRAL))

    assert result.action is DecisionAction.BUY
    assert result.supporting_timeframes == ("M5", "M15")
    assert result.neutral_timeframes == ("H1",)
    assert result.opposing_timeframes == ()


def test_agent_6_sells_with_two_bearish_timeframes_and_no_opposition() -> None:
    result = decide(_set(ForecastDirection.DOWN, ForecastDirection.NEUTRAL, ForecastDirection.DOWN))

    assert result.action is DecisionAction.SELL
    assert result.supporting_timeframes == ("M5", "H1")


def test_agent_6_rejects_opposing_timeframe_directions() -> None:
    result = decide(_set(ForecastDirection.UP, ForecastDirection.DOWN, ForecastDirection.NEUTRAL))

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("conflicting_timeframe_directions",)


def test_agent_6_holds_when_all_timeframes_are_neutral() -> None:
    result = decide(
        _set(
            ForecastDirection.NEUTRAL,
            ForecastDirection.NEUTRAL,
            ForecastDirection.NEUTRAL,
        )
    )

    assert result.action is DecisionAction.HOLD
    assert result.reason_codes == ("all_timeframes_neutral",)


def test_agent_6_holds_without_two_timeframe_confirmation() -> None:
    result = decide(
        _set(ForecastDirection.UP, ForecastDirection.NEUTRAL, ForecastDirection.NEUTRAL)
    )

    assert result.action is DecisionAction.HOLD
    assert result.reason_codes == ("insufficient_directional_confirmation",)


def test_agent_6_fails_closed_when_a_timeframe_is_missing() -> None:
    result = decide([_forecast("M5", ForecastDirection.UP)])

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("missing_or_unexpected_timeframe",)


def test_agent_6_fails_closed_when_forecast_data_is_insufficient() -> None:
    result = decide(
        _set(
            ForecastDirection.UP,
            ForecastDirection.INSUFFICIENT_DATA,
            ForecastDirection.UP,
        )
    )

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("insufficient_forecast_data",)


def test_agent_6_fails_closed_on_duplicate_timeframes() -> None:
    result = decide(
        [
            _forecast("M5", ForecastDirection.UP),
            _forecast("M5", ForecastDirection.UP),
            _forecast("H1", ForecastDirection.UP),
        ]
    )

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("duplicate_timeframe",)


def test_agent_6_fails_closed_on_mismatched_instruments() -> None:
    forecasts = _set(ForecastDirection.UP, ForecastDirection.UP, ForecastDirection.UP)
    forecasts[1] = replace(forecasts[1], instrument="XAUUSD")

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("instrument_mismatch",)


def test_agent_6_fails_closed_when_forecast_direction_is_invalid() -> None:
    forecasts = _set(
        ForecastDirection.UP,
        ForecastDirection.UP,
        ForecastDirection.NEUTRAL,
    )
    forecasts[2] = replace(forecasts[2], direction="UNKNOWN")

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("invalid_forecast_direction",)


def test_agent_6_fails_closed_when_as_of_timestamp_is_not_utc() -> None:
    forecasts = _set(
        ForecastDirection.UP,
        ForecastDirection.UP,
        ForecastDirection.NEUTRAL,
    )
    non_utc = datetime(2026, 12, 21, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    forecasts = [replace(item, as_of_utc=non_utc) for item in forecasts]

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("invalid_as_of_timestamp",)


def test_agent_6_fails_closed_on_mixed_feature_versions() -> None:
    forecasts = _set(
        ForecastDirection.UP,
        ForecastDirection.UP,
        ForecastDirection.NEUTRAL,
    )
    forecasts[2] = replace(forecasts[2], source_feature_version="quant-v4")

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("feature_version_mismatch",)


def test_agent_6_fails_closed_on_invalid_confidence_score() -> None:
    forecasts = _set(
        ForecastDirection.UP,
        ForecastDirection.UP,
        ForecastDirection.NEUTRAL,
    )
    forecasts[0] = replace(forecasts[0], confidence_score=Decimal("NaN"))

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("invalid_forecast_confidence",)


def test_agent_6_fails_closed_on_directional_forecast_warnings() -> None:
    forecasts = _set(
        ForecastDirection.UP,
        ForecastDirection.UP,
        ForecastDirection.NEUTRAL,
    )
    forecasts[0] = replace(forecasts[0], warnings=("STALE_MARKET_DATA",))

    result = decide(forecasts)

    assert result.action is DecisionAction.NO_TRADE
    assert result.reason_codes == ("directional_forecast_has_warnings",)
