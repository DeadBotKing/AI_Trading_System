from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.agents.agent_05_forecasting.calibration import (
    ForecastCalibrationObservation,
    ForecastCalibrationService,
)
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_05_forecasting.statistical import StatisticalForecast


NOW = datetime(2026, 12, 24, 8, 0, tzinfo=UTC)


def _observation(
    *,
    as_of: datetime,
    actual_price: str,
    drift_price: str,
    probabilities: tuple[str, str, str],
    timeframe: str = "M5",
    horizon_bars: int = 12,
) -> ForecastCalibrationObservation:
    interval_minutes = {"M5": 5, "M15": 15, "H1": 60}[timeframe]
    target_time = as_of + timedelta(minutes=interval_minutes * horizon_bars)
    scenario = ScenarioForecast(
        instrument="EURUSD",
        timeframe=timeframe,
        as_of_utc=as_of,
        horizon_bars=horizon_bars,
        bullish_probability=Decimal(probabilities[0]),
        bearish_probability=Decimal(probabilities[1]),
        neutral_probability=Decimal(probabilities[2]),
        bullish_target=Decimal("110"),
        bearish_target=Decimal("90"),
        neutral_low=Decimal("99"),
        neutral_high=Decimal("101"),
        confidence=max(Decimal(value) for value in probabilities),
        uncertainty="Conditional scenario; not a calibrated probability.",
        assumptions=("Closed bars only.",),
        invalidation_conditions=("Regime changes.",),
        evidence=("Ichimoku and momentum features.",),
        model_version="local-llm-test-v1",
    )
    statistical = StatisticalForecast(
        instrument="EURUSD",
        timeframe=timeframe,
        as_of_utc=as_of,
        target_time_utc=target_time,
        horizon_bars=horizon_bars,
        sample_size=100,
        naive_price=Decimal("100"),
        drift_price=Decimal(drift_price),
        lower_80=Decimal("95"),
        upper_80=Decimal("105"),
        lower_95=Decimal("90"),
        upper_95=Decimal("110"),
        mean_log_return_per_bar=Decimal("0"),
        volatility_log_return_per_bar=Decimal("0.01"),
        model_version="log-return-test-v1",
        assumptions=("IID log returns.",),
    )
    return ForecastCalibrationObservation(
        scenario=scenario,
        statistical=statistical,
        actual_price=Decimal(actual_price),
        actual_time_utc=target_time,
        feature_version="quant-v5",
    )


def test_forecast_calibration_reports_brier_log_loss_ece_and_naive_comparison() -> None:
    observations = (
        _observation(
            as_of=NOW,
            actual_price="101.5",
            drift_price="101",
            probabilities=("0.8", "0.1", "0.1"),
        ),
        _observation(
            as_of=NOW + timedelta(hours=1),
            actual_price="98.5",
            drift_price="99",
            probabilities=("0.1", "0.8", "0.1"),
        ),
        _observation(
            as_of=NOW + timedelta(hours=2),
            actual_price="100",
            drift_price="100",
            probabilities=("0.1", "0.1", "0.8"),
        ),
    )

    report = ForecastCalibrationService().evaluate(
        observations,
        bins=10,
        minimum_sample_size=10,
    )

    assert report.sample_size == 3
    assert report.calibration_status == "insufficient_sample"
    assert report.multiclass_brier_score == Decimal("0.06")
    assert report.log_loss == -Decimal("0.8").ln()
    assert report.expected_calibration_error == Decimal("0.2")
    assert report.class_counts == (("UP", 1), ("DOWN", 1), ("NEUTRAL", 1))
    assert len(report.reliability_bins) == 1
    assert report.reliability_bins[0].count == 3
    assert report.reliability_bins[0].mean_confidence == Decimal("0.8")
    assert report.reliability_bins[0].accuracy == Decimal("1")
    assert report.statistical_mae == Decimal("1") / Decimal("3")
    assert report.naive_mae == Decimal("1")
    assert report.statistical_beats_naive is True
    assert report.interval_80_coverage == Decimal("1")
    assert report.interval_95_coverage == Decimal("1")
    assert report.horizon_minutes == 60

    payload = report.to_payload()
    assert payload["multiclass_brier_score"] == "0.06"
    assert payload["class_counts"] == {"UP": 1, "DOWN": 1, "NEUTRAL": 1}


def test_forecast_calibration_marks_sufficient_sample_as_reportable() -> None:
    observations = tuple(
        _observation(
            as_of=NOW + timedelta(minutes=index * 5),
            actual_price="101",
            drift_price="101",
            probabilities=("0.8", "0.1", "0.1"),
        )
        for index in range(3)
    )

    report = ForecastCalibrationService().evaluate(
        observations,
        minimum_sample_size=3,
    )

    assert report.calibration_status == "reportable"


def test_forecast_calibration_rejects_mixed_forecast_cohorts() -> None:
    observations = (
        _observation(
            as_of=NOW,
            actual_price="101",
            drift_price="101",
            probabilities=("0.8", "0.1", "0.1"),
        ),
        _observation(
            as_of=NOW + timedelta(hours=1),
            actual_price="101",
            drift_price="101",
            probabilities=("0.8", "0.1", "0.1"),
            timeframe="M15",
            horizon_bars=4,
        ),
    )

    with pytest.raises(ValueError, match="one homogeneous forecast cohort"):
        ForecastCalibrationService().evaluate(observations)


def test_forecast_calibration_rejects_misaligned_target_time() -> None:
    observation = _observation(
        as_of=NOW,
        actual_price="101",
        drift_price="101",
        probabilities=("0.8", "0.1", "0.1"),
    )
    invalid_statistical = replace(
        observation.statistical,
        target_time_utc=observation.statistical.target_time_utc + timedelta(minutes=5),
    )

    with pytest.raises(ValueError, match="target time does not match"):
        ForecastCalibrationObservation(
            scenario=observation.scenario,
            statistical=invalid_statistical,
            actual_price=observation.actual_price,
            actual_time_utc=observation.actual_time_utc,
            feature_version=observation.feature_version,
        )


def test_forecast_calibration_rejects_duplicate_as_of_timestamps() -> None:
    observation = _observation(
        as_of=NOW,
        actual_price="101",
        drift_price="101",
        probabilities=("0.8", "0.1", "0.1"),
    )

    with pytest.raises(ValueError, match="unique as_of timestamps"):
        ForecastCalibrationService().evaluate((observation, observation))


def test_forecast_calibration_rejects_invalid_actual_price() -> None:
    observation = _observation(
        as_of=NOW,
        actual_price="101",
        drift_price="101",
        probabilities=("0.8", "0.1", "0.1"),
    )

    with pytest.raises(ValueError, match="actual_price must be a finite positive Decimal"):
        ForecastCalibrationObservation(
            scenario=observation.scenario,
            statistical=observation.statistical,
            actual_price=Decimal("NaN"),
            actual_time_utc=observation.actual_time_utc,
            feature_version=observation.feature_version,
        )

def test_forecast_calibration_rejects_actual_price_from_wrong_timestamp() -> None:
    observation = _observation(
        as_of=NOW,
        actual_price="101",
        drift_price="101",
        probabilities=("0.8", "0.1", "0.1"),
    )

    with pytest.raises(ValueError, match="actual_time_utc must match"):
        ForecastCalibrationObservation(
            scenario=observation.scenario,
            statistical=observation.statistical,
            actual_price=observation.actual_price,
            actual_time_utc=observation.actual_time_utc + timedelta(minutes=5),
            feature_version=observation.feature_version,
        )

