"""Tests for Agent 5's validated local-model scenario forecasts."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
from app.agents.agent_05_forecasting.local_model import LocalScenarioForecaster
from app.domain.enums import Timeframe


class FakeProvider:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def analyze(self, *, title, text, schema):
        self.calls.append((title, text, schema))
        return self.result


AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _features():
    return QuantFeatureSet(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        as_of_utc=AS_OF,
        feature_version="quant-v4",
        sample_size=120,
        values={"last_close": Decimal("1.1000"), "atr_14": Decimal("0.0010")},
        warnings=(),
    )


def _result():
    return {
        "instrument": "EURUSD",
        "timeframe": "M5",
        "as_of_utc": AS_OF.isoformat(),
        "horizon_bars": 12,
        "bullish_probability": "0.45",
        "bearish_probability": "0.35",
        "neutral_probability": "0.20",
        "bullish_target": "1.1030",
        "bearish_target": "1.0970",
        "neutral_low": "1.0990",
        "neutral_high": "1.1010",
        "confidence": "0.55",
        "uncertainty": "Event risk and volatility may invalidate the outlook.",
        "assumptions": ["No material unpriced event."],
        "invalidation_conditions": ["A close below recent support."],
        "evidence": ["Latest close and ATR supplied by Agent 2."],
        "model_version": "unsloth-test",
    }


def test_local_forecaster_validates_and_returns_scenarios():
    provider = FakeProvider(_result())
    result = LocalScenarioForecaster(provider, model_version="local-model-v1").forecast(_features())

    assert result.instrument == "EURUSD"
    assert result.model_version == "local-model-v1"
    assert result.bullish_probability + result.bearish_probability + result.neutral_probability == 1
    assert len(provider.calls) == 1
    assert '"last_close": "1.1000"' in provider.calls[0][1]


def test_local_forecaster_rejects_probability_sum():
    result = _result()
    result["neutral_probability"] = "0.5"
    with pytest.raises(ValueError, match="sum to 1"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_rejects_wrong_instrument():
    result = _result()
    result["instrument"] = "XAUUSD"
    with pytest.raises(ValueError, match="instrument"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_rejects_unanchored_price_bands():
    result = _result()
    result["bearish_target"] = "1.1010"
    with pytest.raises(ValueError, match="below the latest close"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_refuses_feature_warnings():
    features = replace(_features(), warnings=("INSUFFICIENT_WARMUP",))
    with pytest.raises(ValueError, match="warnings"):
        LocalScenarioForecaster(FakeProvider(_result()), model_version="test").forecast(features)


def test_local_forecaster_refuses_irregular_bar_cadence():
    features = replace(
        _features(),
        values={**_features().values, "data_quality_status": "irregular_cadence_candidate"},
    )
    with pytest.raises(ValueError, match="irregular or stale market data"):
        LocalScenarioForecaster(FakeProvider(_result()), model_version="test").forecast(features)


def test_local_forecaster_exposes_unclassified_gap_as_model_uncertainty():
    features = replace(
        _features(),
        values={**_features().values, "data_quality_status": "gap_candidate"},
    )
    provider = FakeProvider(_result())
    LocalScenarioForecaster(provider, model_version="test").forecast(features)
    assert '"data_quality_status": "gap_candidate"' in provider.calls[0][1]


def test_local_forecaster_rejects_implausibly_distant_targets() -> None:
    result = _result()
    result["bullish_target"] = "1.5"
    with pytest.raises(ValueError, match="ATR-scaled horizon bound"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_rejects_neutral_range_outside_atr_bound() -> None:
    result = _result()
    result["neutral_high"] = "1.2"
    with pytest.raises(ValueError, match="neutral high exceeds"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_rejects_naive_as_of_timestamp() -> None:
    result = _result()
    result["as_of_utc"] = "2026-12-21T12:00:00"
    with pytest.raises(ValueError, match="UTC-aware"):
        LocalScenarioForecaster(FakeProvider(result), model_version="test").forecast(_features())


def test_local_forecaster_enforces_the_requested_horizon() -> None:
    mismatched_provider = FakeProvider(_result())
    with pytest.raises(ValueError, match="horizon does not match"):
        LocalScenarioForecaster(
            mismatched_provider,
            model_version="test",
        ).forecast(_features(), horizon_bars=4)

    result = _result()
    result["horizon_bars"] = 4
    provider = FakeProvider(result)
    forecast = LocalScenarioForecaster(provider, model_version="test").forecast(
        _features(),
        horizon_bars=4,
    )

    assert forecast.horizon_bars == 4
    assert '"requested_horizon_bars": 4' in provider.calls[0][1]
