"""Agent 10 leakage-resistant sequential walk-forward replay harness.

This module deliberately separates the prediction callback (past-only) from the
scoring callback (which receives the next observation only after the prediction
has been frozen). It is a replay/evaluation primitive, not a broker fill engine.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.data.models import DatasetSnapshot, EvaluationRun, FrozenPrediction, MarketRecord
from app.data.point_in_time import MarketAvailabilityMode
from app.data.snapshots import market_record_snapshot_member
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
    source_record_id: str
    source_content_hash: str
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
        for name, price_value in (
            ("open", self.open),
            ("high", self.high),
            ("low", self.low),
            ("close", self.close),
        ):
            if (
                not isinstance(price_value, Decimal)
                or not price_value.is_finite()
                or price_value <= 0
            ):
                raise ValueError(f"{name} must be a finite positive Decimal")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("bar high is inconsistent")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("bar low is inconsistent")
        if not self.source_record_id.strip():
            raise ValueError("source_record_id must not be empty")
        if len(self.source_content_hash) != 64 or any(
            character not in "0123456789abcdef" for character in self.source_content_hash
        ):
            raise ValueError("source_content_hash must be a lowercase SHA-256 digest")
        if self.spread_points is not None and self.spread_points < 0:
            raise ValueError("spread_points must not be negative")

    def snapshot_member(self) -> dict[str, str]:
        return {
            "domain": "market",
            "record_id": self.source_record_id,
            "content_hash": self.source_content_hash,
        }

    @classmethod
    def from_market_record(
        cls,
        record: MarketRecord,
        *,
        availability_mode: MarketAvailabilityMode = "observed",
        replay_delay: timedelta = timedelta(seconds=2),
    ) -> BarObservation:
        """Build a bar and provenance, optionally using synthetic candle-close replay."""
        if record.record_kind != "bar":
            raise ValueError("walk-forward observations require a market bar record")
        if (record.source_metadata or {}).get("bar_status") != "closed":
            raise ValueError("walk-forward source bar must be explicitly marked closed")
        if record.open is None or record.high is None or record.low is None or record.close is None:
            raise ValueError("market bar record is missing OHLC values")
        member = market_record_snapshot_member(record)
        event_time = record.event_time_utc
        available_at = record.available_at_utc
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=UTC)
        else:
            event_time = event_time.astimezone(UTC)
        if available_at.tzinfo is None:
            available_at = available_at.replace(tzinfo=UTC)
        else:
            available_at = available_at.astimezone(UTC)
        if availability_mode == "bar_close_replay":
            interval = _TIMEFRAME_LENGTHS.get(record.timeframe or "")
            if interval is None or replay_delay < timedelta(0):
                raise ValueError("invalid bar-close replay timeframe or delay")
            available_at = event_time + interval + replay_delay
        elif availability_mode != "observed":
            raise ValueError(f"unsupported availability_mode: {availability_mode!r}")
        return cls(
            instrument=record.instrument,
            timeframe=record.timeframe or "",
            event_time_utc=event_time,
            available_at_utc=available_at,
            open=record.open,
            high=record.high,
            low=record.low,
            close=record.close,
            source_record_id=member["record_id"],
            source_content_hash=member["content_hash"],
            spread_points=record.spread_points,
            quality_flags=tuple(record.quality_flags or ()),
        )


_TIMEFRAME_LENGTHS = {
    "M1": timedelta(minutes=1),
    "M5": timedelta(minutes=5),
    "M15": timedelta(minutes=15),
    "M30": timedelta(minutes=30),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
    "W1": timedelta(days=7),
}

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

    PROTOCOL_VERSION = "walk-forward-sequential-v2"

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
        metadata = dict(run_metadata or {})
        if candidate_version_key is not None:
            if not candidate_version_key.strip():
                raise EvaluationProtocolError("candidate_version_key must not be blank")
            raw_cutoff = metadata.get("research_cutoff_utc")
            if not isinstance(raw_cutoff, str):
                raise EvaluationProtocolError(
                    "candidate evaluation requires research_cutoff_utc in run_metadata"
                )
            try:
                research_cutoff = datetime.fromisoformat(raw_cutoff.replace("Z", "+00:00"))
            except ValueError as exc:
                raise EvaluationProtocolError(
                    "research_cutoff_utc must be an ISO-8601 UTC timestamp"
                ) from exc
            if (
                research_cutoff.tzinfo is None
                or research_cutoff.utcoffset() != UTC.utcoffset(research_cutoff)
            ):
                raise EvaluationProtocolError("research_cutoff_utc must be UTC-aware")
            if research_cutoff > ordered[as_of_start_index].event_time_utc:
                raise EvaluationProtocolError(
                    "research cutoff must not be after the validation start"
                )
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
            snapshot_as_of = snapshot.as_of_utc
            if snapshot_as_of.tzinfo is None:
                snapshot_as_of = snapshot_as_of.replace(tzinfo=UTC)
            else:
                snapshot_as_of = snapshot_as_of.astimezone(UTC)
            if snapshot_as_of < max(bar.available_at_utc for bar in ordered):
                raise EvaluationProtocolError("dataset snapshot predates one or more source bars")
            query_instrument = snapshot.query_spec.get("instrument")
            query_timeframe = snapshot.query_spec.get("timeframe")
            if query_instrument not in (None, ordered[0].instrument):
                raise EvaluationProtocolError("dataset snapshot instrument does not match bars")
            if query_timeframe not in (None, ordered[0].timeframe):
                raise EvaluationProtocolError("dataset snapshot timeframe does not match bars")
            manifest = {
                (str(member.get("record_id")), str(member.get("content_hash")))
                for member in snapshot.member_manifest
                if member.get("domain") == "market"
            }
            required_members = {(bar.source_record_id, bar.source_content_hash) for bar in ordered}
            if not required_members.issubset(manifest):
                raise EvaluationProtocolError(
                    "dataset snapshot does not contain every source bar revision"
                )
            if len({bar.source_record_id for bar in ordered}) != len(ordered):
                raise EvaluationProtocolError("source bar revision identifiers must be unique")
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
                    "validation_start_time_utc": (
                        ordered[as_of_start_index].event_time_utc.isoformat()
                    ),
                    "final_holdout_bars_reserved": final_holdout_bars,
                    "final_holdout_accessed": False,
                    "run_metadata": metadata,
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
                prior_bars = ordered[:target_index]
                prediction_as_of = target.event_time_utc
                history = tuple(
                    bar for bar in prior_bars if bar.available_at_utc <= prediction_as_of
                )
                if len(history) < minimum_observations:
                    raise EvaluationProtocolError(
                        "not enough prior bars were available at the target prediction time"
                    )
                if history[-1].event_time_utc >= prediction_as_of:
                    raise EvaluationProtocolError(
                        "prediction history crosses the target event-time boundary"
                    )
                if target.available_at_utc <= prediction_as_of:
                    raise EvaluationProtocolError(
                        "target bar was already available at prediction time"
                    )
                prediction = dict(predictor(history, prediction_as_of))
                if not prediction:
                    raise EvaluationProtocolError("predictor returned an empty prediction")
                prediction_payload = {
                    "step_index": target_index,
                    "as_of_utc": prediction_as_of.isoformat(),
                    "target_event_time_utc": target.event_time_utc.isoformat(),
                    "history_observation_count": len(history),
                    "prior_bars_excluded_as_unavailable": len(prior_bars) - len(history),
                    "latest_history_event_time_utc": history[-1].event_time_utc.isoformat(),
                    "latest_history_available_at_utc": history[-1].available_at_utc.isoformat(),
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
        passed = bool(scored) and all(bool(item["outcome"].get("passed", False)) for item in scored)
        if callable(acceptance_gate):
            passed = passed and bool(acceptance_gate())
        final_payload = {
            "candidate_version_key": candidate_version_key,
            "instrument": ordered[0].instrument,
            "timeframe": ordered[0].timeframe,
            "observation_count": len(ordered),
            "training_start_index": 0,
            "validation_start_index": as_of_start_index,
            "validation_start_time_utc": (
                ordered[as_of_start_index].event_time_utc.isoformat()
            ),
            "final_holdout_bars_reserved": final_holdout_bars,
            "final_holdout_accessed": False,
            "predictions_frozen": len(frozen),
            "scored_steps": len(scored),
            "metrics": metric_summary,
            "passed": passed,
            "run_metadata": metadata,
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
