"""Out-of-sample calibration and naive-baseline comparison for Agent 5."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.agents.agent_05_forecasting.baseline import ForecastDirection
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_05_forecasting.statistical import StatisticalForecast
from app.domain.enums import Timeframe

CALIBRATION_VERSION = "scenario-calibration-v1"
_EPSILON = Decimal("0.000000000001")
_DIRECTIONS = (
    ForecastDirection.UP,
    ForecastDirection.DOWN,
    ForecastDirection.NEUTRAL,
)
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
class ForecastCalibrationObservation:
    """One frozen scenario forecast paired with its realized target price."""

    scenario: ScenarioForecast
    statistical: StatisticalForecast
    actual_price: Decimal
    actual_time_utc: datetime
    feature_version: str

    def __post_init__(self) -> None:
        if not self.feature_version.strip():
            raise ValueError("feature_version must not be empty")
        if (
            not isinstance(self.actual_price, Decimal)
            or not self.actual_price.is_finite()
            or self.actual_price <= 0
        ):
            raise ValueError("actual_price must be a finite positive Decimal")

        scenario = self.scenario
        statistical = self.statistical
        if (
            statistical.instrument != scenario.instrument
            or statistical.timeframe != scenario.timeframe
            or statistical.as_of_utc != scenario.as_of_utc
            or statistical.horizon_bars != scenario.horizon_bars
        ):
            raise ValueError("scenario and statistical forecast provenance must match")
        try:
            timeframe = Timeframe(scenario.timeframe)
            interval = _TIMEFRAME_INTERVALS[timeframe]
        except (ValueError, KeyError) as exc:
            raise ValueError("unsupported calibration timeframe") from exc
        expected_target_time = scenario.as_of_utc + interval * scenario.horizon_bars
        if statistical.target_time_utc != expected_target_time:
            raise ValueError("statistical target time does not match scenario horizon")
        if (
            self.actual_time_utc.tzinfo is None
            or self.actual_time_utc.utcoffset() != UTC.utcoffset(self.actual_time_utc)
            or self.actual_time_utc != statistical.target_time_utc
        ):
            raise ValueError("actual_time_utc must match the forecast target time in UTC")

        probabilities = (
            scenario.bullish_probability,
            scenario.bearish_probability,
            scenario.neutral_probability,
        )
        if any(
            not probability.is_finite() or not Decimal(0) <= probability <= Decimal(1)
            for probability in probabilities
        ):
            raise ValueError("scenario probabilities must be finite values between 0 and 1")
        total = sum(probabilities, Decimal(0))
        if total <= 0 or abs(total - Decimal(1)) > Decimal("0.001"):
            raise ValueError("scenario probabilities must sum to 1")
        for value in (
            statistical.naive_price,
            statistical.drift_price,
            statistical.lower_80,
            statistical.upper_80,
            statistical.lower_95,
            statistical.upper_95,
        ):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError("statistical forecast prices must be finite and positive")
        if statistical.lower_80 > statistical.upper_80:
            raise ValueError("80 percent interval bounds are invalid")
        if statistical.lower_95 > statistical.upper_95:
            raise ValueError("95 percent interval bounds are invalid")

    @property
    def actual_direction(self) -> ForecastDirection:
        if self.actual_price > self.statistical.naive_price:
            return ForecastDirection.UP
        if self.actual_price < self.statistical.naive_price:
            return ForecastDirection.DOWN
        return ForecastDirection.NEUTRAL


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    """Top-label reliability statistics for one confidence interval."""

    lower_bound: Decimal
    upper_bound: Decimal
    count: int
    mean_confidence: Decimal
    accuracy: Decimal


@dataclass(frozen=True, slots=True)
class ForecastCalibrationReport:
    """Calibration and statistical-versus-naive evaluation for one forecast cohort."""

    calibration_version: str
    instrument: str
    timeframe: str
    horizon_bars: int
    horizon_minutes: int
    model_version: str
    schema_version: str
    statistical_model_version: str
    feature_version: str
    sample_size: int
    minimum_sample_size: int
    calibration_status: str
    multiclass_brier_score: Decimal
    log_loss: Decimal
    expected_calibration_error: Decimal
    class_counts: tuple[tuple[str, int], ...]
    reliability_bins: tuple[ReliabilityBin, ...]
    statistical_mae: Decimal
    naive_mae: Decimal
    statistical_rmse: Decimal
    naive_rmse: Decimal
    interval_80_coverage: Decimal
    interval_95_coverage: Decimal
    statistical_beats_naive: bool

    def to_payload(self) -> dict[str, Any]:
        return {
            "calibration_version": self.calibration_version,
            "instrument": self.instrument,
            "timeframe": self.timeframe,
            "horizon_bars": self.horizon_bars,
            "horizon_minutes": self.horizon_minutes,
            "model_version": self.model_version,
            "schema_version": self.schema_version,
            "statistical_model_version": self.statistical_model_version,
            "feature_version": self.feature_version,
            "sample_size": self.sample_size,
            "minimum_sample_size": self.minimum_sample_size,
            "calibration_status": self.calibration_status,
            "multiclass_brier_score": str(self.multiclass_brier_score),
            "log_loss": str(self.log_loss),
            "expected_calibration_error": str(self.expected_calibration_error),
            "class_counts": dict(self.class_counts),
            "reliability_bins": [
                {
                    "lower_bound": str(item.lower_bound),
                    "upper_bound": str(item.upper_bound),
                    "count": item.count,
                    "mean_confidence": str(item.mean_confidence),
                    "accuracy": str(item.accuracy),
                }
                for item in self.reliability_bins
            ],
            "statistical_mae": str(self.statistical_mae),
            "naive_mae": str(self.naive_mae),
            "statistical_rmse": str(self.statistical_rmse),
            "naive_rmse": str(self.naive_rmse),
            "interval_80_coverage": str(self.interval_80_coverage),
            "interval_95_coverage": str(self.interval_95_coverage),
            "statistical_beats_naive": self.statistical_beats_naive,
        }


class ForecastCalibrationService:
    """Evaluate frozen three-class probabilities and compare price forecasts to random walk."""

    def evaluate(
        self,
        observations: Sequence[ForecastCalibrationObservation],
        *,
        bins: int = 10,
        minimum_sample_size: int = 100,
    ) -> ForecastCalibrationReport:
        if not observations:
            raise ValueError("at least one calibration observation is required")
        if not 2 <= bins <= 20:
            raise ValueError("bins must be between 2 and 20")
        if minimum_sample_size < 1:
            raise ValueError("minimum_sample_size must be positive")

        first = observations[0]
        scenario = first.scenario
        statistical = first.statistical
        cohort = {
            (
                item.scenario.instrument,
                item.scenario.timeframe,
                item.scenario.horizon_bars,
                item.scenario.model_version,
                item.scenario.schema_version,
                item.statistical.model_version,
                item.feature_version,
            )
            for item in observations
        }
        if len(cohort) != 1:
            raise ValueError(
                "calibration observations must belong to one homogeneous forecast cohort"
            )
        as_of_times = [item.scenario.as_of_utc for item in observations]
        if len(set(as_of_times)) != len(as_of_times):
            raise ValueError("calibration observations must have unique as_of timestamps")

        timeframe = Timeframe(scenario.timeframe)
        interval = _TIMEFRAME_INTERVALS[timeframe]
        horizon_minutes = int(interval.total_seconds() // 60) * scenario.horizon_bars
        class_counts = {direction: 0 for direction in _DIRECTIONS}
        brier_total = Decimal(0)
        log_loss_total = Decimal(0)
        bin_counts = [0 for _ in range(bins)]
        bin_confidence = [Decimal(0) for _ in range(bins)]
        bin_correct = [0 for _ in range(bins)]
        statistical_errors: list[Decimal] = []
        naive_errors: list[Decimal] = []
        statistical_squared_errors: list[Decimal] = []
        naive_squared_errors: list[Decimal] = []
        covered_80 = 0
        covered_95 = 0

        for observation in observations:
            forecast = observation.scenario
            actual = observation.actual_direction
            raw_probabilities = {
                ForecastDirection.UP: forecast.bullish_probability,
                ForecastDirection.DOWN: forecast.bearish_probability,
                ForecastDirection.NEUTRAL: forecast.neutral_probability,
            }
            total_probability = sum(raw_probabilities.values(), Decimal(0))
            probabilities = {
                direction: value / total_probability
                for direction, value in raw_probabilities.items()
            }
            class_counts[actual] += 1
            for direction in _DIRECTIONS:
                realized = Decimal(1) if actual is direction else Decimal(0)
                brier_total += (probabilities[direction] - realized) ** 2
            log_loss_total -= max(probabilities[actual], _EPSILON).ln()

            predicted = max(_DIRECTIONS, key=lambda direction: probabilities[direction])
            confidence = probabilities[predicted]
            bin_index = min(int(confidence * bins), bins - 1)
            bin_counts[bin_index] += 1
            bin_confidence[bin_index] += confidence
            bin_correct[bin_index] += int(predicted is actual)

            actual_price = observation.actual_price
            stat_error = abs(observation.statistical.drift_price - actual_price)
            naive_error = abs(observation.statistical.naive_price - actual_price)
            statistical_errors.append(stat_error)
            naive_errors.append(naive_error)
            statistical_squared_errors.append(stat_error**2)
            naive_squared_errors.append(naive_error**2)
            covered_80 += int(
                observation.statistical.lower_80 <= actual_price <= observation.statistical.upper_80
            )
            covered_95 += int(
                observation.statistical.lower_95 <= actual_price <= observation.statistical.upper_95
            )

        sample_size = len(observations)
        denominator = Decimal(sample_size)
        reliability_bins: list[ReliabilityBin] = []
        expected_calibration_error = Decimal(0)
        for index, count in enumerate(bin_counts):
            if count == 0:
                continue
            mean_confidence = bin_confidence[index] / Decimal(count)
            accuracy = Decimal(bin_correct[index]) / Decimal(count)
            expected_calibration_error += (
                Decimal(count) / denominator * abs(mean_confidence - accuracy)
            )
            reliability_bins.append(
                ReliabilityBin(
                    lower_bound=Decimal(index) / Decimal(bins),
                    upper_bound=Decimal(index + 1) / Decimal(bins),
                    count=count,
                    mean_confidence=mean_confidence,
                    accuracy=accuracy,
                )
            )

        statistical_mae = sum(statistical_errors, Decimal(0)) / denominator
        naive_mae = sum(naive_errors, Decimal(0)) / denominator
        statistical_rmse = (sum(statistical_squared_errors, Decimal(0)) / denominator).sqrt()
        naive_rmse = (sum(naive_squared_errors, Decimal(0)) / denominator).sqrt()
        return ForecastCalibrationReport(
            calibration_version=CALIBRATION_VERSION,
            instrument=scenario.instrument,
            timeframe=scenario.timeframe,
            horizon_bars=scenario.horizon_bars,
            horizon_minutes=horizon_minutes,
            model_version=scenario.model_version,
            schema_version=scenario.schema_version,
            statistical_model_version=statistical.model_version,
            feature_version=first.feature_version,
            sample_size=sample_size,
            minimum_sample_size=minimum_sample_size,
            calibration_status=(
                "reportable" if sample_size >= minimum_sample_size else "insufficient_sample"
            ),
            multiclass_brier_score=brier_total / denominator,
            log_loss=log_loss_total / denominator,
            expected_calibration_error=expected_calibration_error,
            class_counts=tuple(
                (direction.value, class_counts[direction]) for direction in _DIRECTIONS
            ),
            reliability_bins=tuple(reliability_bins),
            statistical_mae=statistical_mae,
            naive_mae=naive_mae,
            statistical_rmse=statistical_rmse,
            naive_rmse=naive_rmse,
            interval_80_coverage=Decimal(covered_80) / denominator,
            interval_95_coverage=Decimal(covered_95) / denominator,
            statistical_beats_naive=statistical_mae < naive_mae,
        )
