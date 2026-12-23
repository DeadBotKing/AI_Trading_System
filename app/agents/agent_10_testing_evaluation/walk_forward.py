"""Agent 10 leakage-resistant sequential walk-forward replay harness.

This module deliberately separates the prediction callback (past-only) from the
scoring callback (which receives the next observation only after the prediction
has been frozen). It is a replay/evaluation primitive, not a broker fill engine.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.data.models import DatasetSnapshot, EvaluationRun, FrozenPrediction
from app.domain.hashing import canonical_payload_sha256


class EvaluationProtocolError(ValueError):
    """The replay inputs or evaluation lifecycle violate the protocol."""


@dataclass(frozen=True, slots=True)
class BarObservation:
    instrument: str
    timeframe: str
    event_time_utc: datetime
    available_at_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    spread_points: int | None = None
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for value in (self.event_time_utc, self.available_at_utc):
            if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
                raise ValueError("bar timestamps must be UTC-aware")
        if self.available_at_utc < self.event_time_utc:
            raise ValueError("bar cannot be available before its event time")
        if not self.instrument.strip() or not self.timeframe.strip():
            raise ValueError("instrument and timeframe are required")
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError("OHLC values must be positive")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("bar high is inconsistent")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("bar low is inconsistent")
        if self.spread_points is not None and self.spread_points < 0:
            raise ValueError("spread_points must not be negative")


Predictor = Callable[[Sequence[BarObservation], datetime], Mapping[str, Any]]
Scorer = Callable[[Mapping[str, Any], BarObservation], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class WalkForwardResult:
    run_key: str
    status: str
    predictions_frozen: int
    scored_steps: int
    metrics: dict[str, Any]
    final_holdout_accessed: bool


class WalkForwardEvaluator:
    """Run sequential replay with an untouched final holdout and immutable freezes."""

    PROTOCOL_VERSION = "walk-forward-sequential-v1"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def run(
        self,
        *,
        run_key: str,
        snapshot_id: int,
        observations: Sequence[BarObservation],
        predictor: Predictor,
        scorer: Scorer,
        as_of_start_index: int,
        final_holdout_bars: int,
        seed: int,
        candidate_version_key: str | None = None,
        minimum_observations: int = 2,
        run_metadata: Mapping[str, Any] | None = None,
    ) -> WalkForwardResult:
        if not run_key.strip() or len(run_key) > 160:
            raise EvaluationProtocolError("run_key must contain 1..160 characters")
        if final_holdout_bars < 1:
            raise EvaluationProtocolError("at least one final holdout bar must be reserved")
        if minimum_observations < 1 or as_of_start_index < minimum_observations:
            raise EvaluationProtocolError("invalid initial training window")
        if len(observations) <= as_of_start_index + final_holdout_bars:
            raise EvaluationProtocolError(
                "not enough observations for train, validation and holdout"
            )
        ordered = tuple(observations)
        if any(
            ordered[index].event_time_utc >= ordered[index + 1].event_time_utc
            for index in range(len(ordered) - 1)
        ):
            raise EvaluationProtocolError("observations must be strictly chronological")
        if len({(bar.instrument, bar.timeframe) for bar in ordered}) != 1:
            raise EvaluationProtocolError("one run must contain exactly one instrument/timeframe")
        if any(bar.quality_flags for bar in ordered[: len(ordered) - final_holdout_bars]):
            raise EvaluationProtocolError(
                "development-window bars with quality flags are not eligible"
            )
        with self._sessions.begin() as session:
            snapshot = session.get(DatasetSnapshot, snapshot_id)
            if snapshot is None:
                raise EvaluationProtocolError("dataset snapshot does not exist")
            if not DatasetSnapshotHash.verify(snapshot):
                raise EvaluationProtocolError("dataset snapshot hash verification failed")
            existing = session.scalar(select(EvaluationRun).where(EvaluationRun.run_key == run_key))
            if existing is not None:
                raise EvaluationProtocolError(
                    "run_key already exists; evaluation runs are immutable"
                )
            run = EvaluationRun(
                run_key=run_key,
                dataset_snapshot_id=snapshot_id,
                protocol_version=self.PROTOCOL_VERSION,
                seed=seed,
                status="running",
                payload={
                    "candidate_version_key": candidate_version_key,
                    "instrument": ordered[0].instrument,
                    "timeframe": ordered[0].timeframe,
                    "observation_count": len(ordered),
                    "training_start_index": 0,
                    "validation_start_index": as_of_start_index,
                    "final_holdout_bars_reserved": final_holdout_bars,
                    "final_holdout_accessed": False,
                    "run_metadata": dict(run_metadata or {}),
                    "predictions": [],
                },
            )
            session.add(run)
            session.flush()
            run_id = run.id

        frozen: list[dict[str, Any]] = []
        scored: list[dict[str, Any]] = []
        # The final holdout is not passed to either callback or included in scoring.
        development_end = len(ordered) - final_holdout_bars
        try:
            for target_index in range(as_of_start_index, development_end):
                target = ordered[target_index]
                history = ordered[:target_index]
                if not history or history[-1].event_time_utc >= target.event_time_utc:
                    raise EvaluationProtocolError("prediction history crosses the target boundary")
                if any(bar.available_at_utc > target.event_time_utc for bar in history):
                    raise EvaluationProtocolError(
                        "history contains data unavailable at prediction time"
                    )
                prediction = dict(predictor(history, history[-1].event_time_utc))
                if not prediction:
                    raise EvaluationProtocolError("predictor returned an empty prediction")
                prediction_payload = {
                    "step_index": target_index,
                    "as_of_utc": history[-1].event_time_utc.isoformat(),
                    "target_event_time_utc": target.event_time_utc.isoformat(),
                    "prediction": prediction,
                }
                prediction_hash = canonical_payload_sha256(prediction_payload)
                with self._sessions.begin() as session:
                    session.add(
                        FrozenPrediction(
                            evaluation_run_id=run_id,
                            prediction_hash=prediction_hash,
                            frozen_at_utc=datetime.now(UTC),
                            payload=prediction_payload,
                        )
                    )
                    session.flush()
                frozen.append(prediction_payload)

                # Only after the frozen prediction transaction commits is target revealed.
                outcome = dict(scorer(prediction, target))
                scored.append(
                    {
                        "step_index": target_index,
                        "target_event_time_utc": target.event_time_utc.isoformat(),
                        "outcome": outcome,
                    }
                )
            finalize = getattr(scorer, "finalize", None)
            if callable(finalize):
                finalize(ordered[development_end - 1])
        except Exception as exc:
            with self._sessions.begin() as session:
                failed_run = session.scalar(select(EvaluationRun).where(EvaluationRun.id == run_id))
                if failed_run is not None:
                    failed_run.status = "failed"
                    failed_run.payload = {
                        **failed_run.payload,
                        "predictions_frozen": len(frozen),
                        "scored_steps": len(scored),
                        "failure_type": type(exc).__name__,
                        "final_holdout_accessed": False,
                    }
            raise

        metric_summary = self._aggregate(scored)
        scorer_summary = getattr(scorer, "summary", None)
        if callable(scorer_summary):
            metric_summary["trading_simulation"] = scorer_summary()
        acceptance_gate = getattr(scorer, "acceptance_passed", None)
        passed = bool(scored) and all(
            bool(item["outcome"].get("passed", False)) for item in scored
        )
        if callable(acceptance_gate):
            passed = passed and bool(acceptance_gate())
        final_payload = {
            "candidate_version_key": candidate_version_key,
            "instrument": ordered[0].instrument,
            "timeframe": ordered[0].timeframe,
            "observation_count": len(ordered),
            "training_start_index": 0,
            "validation_start_index": as_of_start_index,
            "final_holdout_bars_reserved": final_holdout_bars,
            "final_holdout_accessed": False,
            "predictions_frozen": len(frozen),
            "scored_steps": len(scored),
            "metrics": metric_summary,
            "passed": passed,
            "run_metadata": dict(run_metadata or {}),
        }
        with self._sessions.begin() as session:
            completed_run = session.scalar(select(EvaluationRun).where(EvaluationRun.id == run_id))
            if completed_run is None:
                raise RuntimeError("evaluation run disappeared")
            completed_run.status = "completed"
            completed_run.payload = final_payload
        return WalkForwardResult(
            run_key=run_key,
            status="completed",
            predictions_frozen=len(frozen),
            scored_steps=len(scored),
            metrics=metric_summary,
            final_holdout_accessed=False,
        )

    @staticmethod
    def _aggregate(scored: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        passed = sum(bool(item["outcome"].get("passed", False)) for item in scored)
        errors: list[Decimal] = []
        for item in scored:
            raw = item["outcome"].get("absolute_error")
            if raw is not None:
                try:
                    value = Decimal(str(raw))
                except (InvalidOperation, ValueError) as exc:
                    raise EvaluationProtocolError("scorer returned invalid absolute_error") from exc
                if not value.is_finite() or value < 0:
                    raise EvaluationProtocolError("absolute_error must be finite and non-negative")
                errors.append(value)
        return {
            "scored_steps": len(scored),
            "passed_steps": passed,
            "pass_rate": str(Decimal(passed) / Decimal(len(scored))) if scored else "0",
            "mae": str(sum(errors, Decimal("0")) / Decimal(len(errors))) if errors else None,
            "absolute_error_observations": len(errors),
        }


class DatasetSnapshotHash:
    """Keep snapshot verification local to the evaluator without trusting payload text."""

    @staticmethod
    def verify(row: DatasetSnapshot) -> bool:
        from app.data.snapshots import SnapshotService

        return SnapshotService.verify(row)
