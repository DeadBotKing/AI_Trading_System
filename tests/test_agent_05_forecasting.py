"""Unit tests for Agent 5's deterministic forecasting baseline."""

from datetime import UTC, datetime
from decimal import Decimal

from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
from app.agents.agent_05_forecasting.baseline import (
    ForecastDirection,
    forecast_direction,
)
from app.domain.enums import Timeframe


def _features(
    *,
    sample_size: int = 100,
    regime: str = "uptrend",
    macd: Decimal = Decimal("2"),
    macd_signal: Decimal = Decimal("1"),
    rsi: Decimal = Decimal("60"),
    warnings: tuple[str, ...] = (),
) -> QuantFeatureSet:
    return QuantFeatureSet(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        as_of_utc=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        feature_version="quant-v1",
        sample_size=sample_size,
        values={
            "market_regime": regime,
            "macd": macd,
            "macd_signal": macd_signal,
            "rsi_14": rsi,
        },
        warnings=warnings,
    )


def test_agent_5_returns_up_when_trend_momentum_and_rsi_agree() -> None:
    result = forecast_direction(_features())

    assert result.direction is ForecastDirection.UP
    assert result.confidence_score == Decimal("1")
    assert len(result.evidence) == 3
    assert result.warnings == ()
    assert result.model_version == "forecast-rules-v1"


def test_agent_5_returns_down_when_bearish_signals_agree() -> None:
    result = forecast_direction(
        _features(
            regime="downtrend",
            macd=Decimal("-2"),
            macd_signal=Decimal("-1"),
            rsi=Decimal("35"),
        )
    )

    assert result.direction is ForecastDirection.DOWN
    assert result.confidence_score == Decimal("1")


def test_agent_5_fails_closed_when_sample_is_too_small() -> None:
    result = forecast_direction(_features(sample_size=20))

    assert result.direction is ForecastDirection.INSUFFICIENT_DATA
    assert result.confidence_score == Decimal("0")
    assert "sample_size_below_50" in result.warnings


def test_agent_5_fails_closed_when_quant_features_have_warnings() -> None:
    result = forecast_direction(_features(warnings=("INSUFFICIENT_WARMUP:rsi_14",)))

    assert result.direction is ForecastDirection.INSUFFICIENT_DATA
    assert result.confidence_score == Decimal("0")
    assert result.warnings == ("INSUFFICIENT_WARMUP:rsi_14",)


def test_agent_5_returns_neutral_when_signals_conflict() -> None:
    result = forecast_direction(
        _features(
            regime="uptrend",
            macd=Decimal("-2"),
            macd_signal=Decimal("-1"),
            rsi=Decimal("50"),
        )
    )

    assert result.direction is ForecastDirection.NEUTRAL
    assert result.warnings == ("signals_conflict_or_no_directional_consensus",)
