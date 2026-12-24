"""Unit tests for Agent 5's Ichimoku-aware forecasting baseline."""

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
    price_vs_cloud: str = "above",
    cloud_bias: str = "bullish",
    tk_state: str = "bullish",
    chikou_state: str = "bullish",
    warnings: tuple[str, ...] = (),
    data_quality_status: str | None = None,
) -> QuantFeatureSet:
    return QuantFeatureSet(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        as_of_utc=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        feature_version="quant-v5",
        sample_size=sample_size,
        values={
            "market_regime": regime,
            "macd": macd,
            "macd_signal": macd_signal,
            "rsi_14": rsi,
            "ichimoku_price_vs_cloud": price_vs_cloud,
            "ichimoku_cloud_bias": cloud_bias,
            "ichimoku_tk_state": tk_state,
            "ichimoku_chikou_state": chikou_state,
            "data_quality_status": data_quality_status,
        },
        warnings=warnings,
    )


def test_agent_5_returns_up_when_four_components_agree() -> None:
    result = forecast_direction(_features())

    assert result.direction is ForecastDirection.UP
    assert result.confidence_score == Decimal("1")
    assert (result.up_votes, result.down_votes, result.neutral_votes) == (4, 0, 0)
    assert result.total_votes == 4
    assert len(result.evidence) == 4
    assert result.warnings == ()
    assert result.model_version == "forecast-rules-ichimoku-v3"


def test_agent_5_returns_up_with_three_votes_and_neutral_ichimoku() -> None:
    result = forecast_direction(
        _features(
            price_vs_cloud="inside",
            cloud_bias="flat",
            tk_state="neutral",
            chikou_state="neutral",
        )
    )

    assert result.direction is ForecastDirection.UP
    assert result.confidence_score == Decimal("0.75")
    assert (result.up_votes, result.down_votes, result.neutral_votes) == (3, 0, 1)


def test_agent_5_returns_down_when_bearish_components_agree() -> None:
    result = forecast_direction(
        _features(
            regime="downtrend",
            macd=Decimal("-2"),
            macd_signal=Decimal("-1"),
            rsi=Decimal("35"),
            price_vs_cloud="below",
            cloud_bias="bearish",
            tk_state="bearish",
            chikou_state="bearish",
        )
    )

    assert result.direction is ForecastDirection.DOWN
    assert result.confidence_score == Decimal("1")
    assert result.down_votes == 4


def test_agent_5_fails_closed_when_sample_is_too_small() -> None:
    result = forecast_direction(_features(sample_size=50))

    assert result.direction is ForecastDirection.INSUFFICIENT_DATA
    assert result.confidence_score == Decimal("0")
    assert "sample_size_below_78" in result.warnings


def test_agent_5_fails_closed_when_quant_features_have_warnings() -> None:
    result = forecast_direction(_features(warnings=("INSUFFICIENT_WARMUP:rsi_14",)))

    assert result.direction is ForecastDirection.INSUFFICIENT_DATA
    assert result.confidence_score == Decimal("0")
    assert result.warnings == ("INSUFFICIENT_WARMUP:rsi_14",)


def test_agent_5_returns_neutral_when_components_conflict() -> None:
    result = forecast_direction(
        _features(
            regime="uptrend",
            macd=Decimal("-2"),
            macd_signal=Decimal("-1"),
            rsi=Decimal("50"),
            price_vs_cloud="below",
            cloud_bias="bearish",
            tk_state="bearish",
            chikou_state="bearish",
        )
    )

    assert result.direction is ForecastDirection.NEUTRAL
    assert result.up_votes == 1
    assert result.down_votes == 2
    assert result.neutral_votes == 1
    assert result.warnings == ("no_three_of_four_directional_consensus",)

def test_agent_5_fails_closed_on_irregular_or_stale_market_data() -> None:
    result = forecast_direction(
        _features(data_quality_status="irregular_cadence_candidate")
    )

    assert result.direction is ForecastDirection.INSUFFICIENT_DATA
    assert result.warnings == (
        "market_data_quality_blocked:irregular_cadence_candidate",
    )

