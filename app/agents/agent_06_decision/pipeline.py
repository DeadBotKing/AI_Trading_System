"""Snapshot-verified Agent 2 -> Agent 5 -> Agent 6 decision pipeline."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.agents.agent_02_quant_analysis.indicators import PriceBar, QuantFeatureSet
from app.agents.agent_02_quant_analysis.service import (
    PersistedQuantAnalysis,
    QuantAnalysisService,
)
from app.agents.agent_05_forecasting.baseline import (
    ForecastResult,
    forecast_direction,
)
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_05_forecasting.repository import (
    ForecastRepository,
    PersistedForecast,
)
from app.agents.agent_05_forecasting.statistical import (
    StatisticalForecast,
    StatisticalForecaster,
)
from app.agents.agent_06_decision.engine import DecisionResult
from app.agents.agent_06_decision.local_assessment import (
    DecisionNarrative,
    LocalDecisionExplainer,
)
from app.agents.agent_06_decision.proposal import (
    ProposalPolicy,
    build_trade_decision,
)
from app.agents.agent_06_decision.repository import (
    PersistedTradeProposal,
    TradeProposalRepository,
)
from app.agents.agent_06_decision.scenario_consensus import decide_with_scenarios
from app.data.models import DatasetSnapshot, FeatureSet
from app.data.snapshots import SnapshotService
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import DecisionAction, Timeframe

_REQUIRED_TIMEFRAMES = (Timeframe.M5, Timeframe.M15, Timeframe.H1)
_TIMEFRAME_MINUTES = {
    Timeframe.M5: 5,
    Timeframe.M15: 15,
    Timeframe.H1: 60,
}


class ScenarioForecaster(Protocol):
    def forecast(
        self, features: QuantFeatureSet, *, horizon_bars: int = 12
    ) -> ScenarioForecast: ...


@dataclass(frozen=True, slots=True)
class Agent05Agent06Run:
    """Complete, persisted output of one point-in-time forecast/decision cycle."""

    instrument: str
    as_of_utc: datetime
    decision_time_utc: datetime
    target_time_utc: datetime
    technical_forecasts: tuple[ForecastResult, ...]
    scenario_forecasts: tuple[ScenarioForecast, ...]
    statistical_forecasts: tuple[StatisticalForecast, ...]
    decision: DecisionResult
    narrative: DecisionNarrative | None
    proposal: TradeDecision
    persisted_forecasts: tuple[PersistedForecast, ...]
    persisted_proposal: PersistedTradeProposal
    warnings: tuple[str, ...]


class Agent05Agent06Pipeline:
    """Verify Agent 2 source snapshots, run Agent 5 models, and gate Agent 6 proposals.

    All three timeframes must share one as-of timestamp and one elapsed forecast
    horizon. Forecast and proposal writes are atomic within a savepoint. The
    caller owns the outer transaction and must commit or roll it back.
    """

    def __init__(
        self,
        session: Session,
        *,
        scenario_forecaster: ScenarioForecaster,
        decision_explainer: LocalDecisionExplainer | None = None,
        proposal_policy: ProposalPolicy | None = None,
        forecast_repository: ForecastRepository | None = None,
        proposal_repository: TradeProposalRepository | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session = session
        self._scenario_forecaster = scenario_forecaster
        self._decision_explainer = decision_explainer
        self._proposal_policy = proposal_policy if proposal_policy is not None else ProposalPolicy()
        self._forecast_repository = forecast_repository or ForecastRepository()
        self._proposal_repository = proposal_repository or TradeProposalRepository()
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def _verify_analysis(
        self,
        timeframe: Timeframe,
        analysis: PersistedQuantAnalysis,
    ) -> tuple[PersistedQuantAnalysis, tuple[PriceBar, ...]]:
        features = analysis.features
        if features.timeframe is not timeframe:
            raise ValueError("Agent 2 feature timeframe does not match its mapping key")
        snapshot = self._session.get(DatasetSnapshot, analysis.snapshot_id)
        feature_row = self._session.get(FeatureSet, analysis.feature_set_id)
        if snapshot is None or not SnapshotService.verify(snapshot):
            raise ValueError("Agent 2 source snapshot is missing or failed hash verification")
        if feature_row is None:
            raise ValueError("Agent 2 feature-set row does not exist")
        query_spec = snapshot.query_spec
        if not isinstance(query_spec, dict):
            raise ValueError("Agent 2 snapshot query specification is invalid")
        if (
            query_spec.get("agent") != "agent_02_quant_analysis"
            or query_spec.get("instrument") != features.instrument
            or query_spec.get("timeframe") != timeframe.value
            or query_spec.get("feature_version") != features.feature_version
            or self._utc(snapshot.as_of_utc) != self._utc(features.as_of_utc)
        ):
            raise ValueError("Agent 2 snapshot provenance does not match its feature output")
        if (
            feature_row.source_snapshot_id != snapshot.id
            or feature_row.instrument != features.instrument
            or feature_row.timeframe != timeframe.value
            or feature_row.feature_version != features.feature_version
            or self._utc(feature_row.as_of_utc) != self._utc(features.as_of_utc)
        ):
            raise ValueError("Agent 2 feature-set provenance is inconsistent")

        support_window = query_spec.get("support_resistance_window")
        replay_seconds = query_spec.get("replay_delay_seconds")
        availability_mode = query_spec.get("availability_mode")
        if type(support_window) is not int or support_window < 5:
            raise ValueError("Agent 2 snapshot has an invalid support/resistance window")
        if (
            not isinstance(replay_seconds, (int, float))
            or isinstance(replay_seconds, bool)
            or not math.isfinite(float(replay_seconds))
            or replay_seconds < 0
        ):
            raise ValueError("Agent 2 snapshot has an invalid replay delay")
        if availability_mode not in ("observed", "bar_close_replay"):
            raise ValueError("Agent 2 snapshot has an unsupported availability mode")

        service = QuantAnalysisService(self._session)
        verified = service.analyze_and_persist(
            instrument=features.instrument,
            timeframe=timeframe,
            as_of_utc=features.as_of_utc,
            support_resistance_window=support_window,
            availability_mode=availability_mode,
            replay_delay=timedelta(seconds=float(replay_seconds)),
            snapshot_manifest_version=query_spec.get("manifest_version"),
        )
        if (
            verified.snapshot_id != analysis.snapshot_id
            or verified.feature_set_id != analysis.feature_set_id
            or verified.features != features
        ):
            raise ValueError("Agent 2 output could not be reproduced from its immutable snapshot")
        bars = service.load_closed_bars(
            instrument=features.instrument,
            timeframe=timeframe,
            as_of_utc=features.as_of_utc,
            availability_mode=availability_mode,
            replay_delay=timedelta(seconds=float(replay_seconds)),
        )
        if len(bars) != features.sample_size:
            raise ValueError("Agent 2 feature sample size does not match its source bars")
        return verified, bars

    @staticmethod
    def _technical_payload(item: ForecastResult) -> dict[str, Any]:
        return {
            "direction": item.direction.value,
            "agreement_score_not_probability": str(item.confidence_score),
            "up_votes": item.up_votes,
            "down_votes": item.down_votes,
            "neutral_votes": item.neutral_votes,
            "total_votes": item.total_votes,
            "evidence": list(item.evidence),
            "warnings": list(item.warnings),
            "model_version": item.model_version,
            "source_feature_version": item.source_feature_version,
        }

    @staticmethod
    def _statistical_payload(item: StatisticalForecast) -> dict[str, Any]:
        return {
            "target_time_utc": item.target_time_utc.isoformat(),
            "horizon_bars": item.horizon_bars,
            "sample_size": item.sample_size,
            "naive_price": str(item.naive_price),
            "drift_price": str(item.drift_price),
            "lower_80": str(item.lower_80),
            "upper_80": str(item.upper_80),
            "lower_95": str(item.lower_95),
            "upper_95": str(item.upper_95),
            "mean_log_return_per_bar": str(item.mean_log_return_per_bar),
            "volatility_log_return_per_bar": str(item.volatility_log_return_per_bar),
            "assumptions": list(item.assumptions),
        }

    def run(
        self,
        analyses: Mapping[Timeframe, PersistedQuantAnalysis],
        *,
        correlation_id: str,
        now_utc: datetime,
        quote: MarketQuote | None,
        horizon_minutes: int = 60,
    ) -> Agent05Agent06Run:
        """Run one frozen M5/M15/H1 cycle and persist all outputs atomically."""
        if not correlation_id.strip() or len(correlation_id) > 128:
            raise ValueError("correlation_id must contain 1..128 characters")
        if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
            raise ValueError("now_utc must be timezone-aware UTC")
        if type(horizon_minutes) is not int or horizon_minutes <= 0 or horizon_minutes % 60:
            raise ValueError("horizon_minutes must be a positive multiple of 60")
        horizon_bars = {
            timeframe: horizon_minutes // _TIMEFRAME_MINUTES[timeframe]
            for timeframe in _REQUIRED_TIMEFRAMES
        }
        if any(not 1 <= count <= 1000 for count in horizon_bars.values()):
            raise ValueError("requested horizon exceeds the supported per-timeframe bar limit")
        if set(analyses) != set(_REQUIRED_TIMEFRAMES):
            raise ValueError("exactly M5, M15 and H1 persisted Agent 2 analyses are required")

        verified: dict[Timeframe, PersistedQuantAnalysis] = {}
        bars_by_timeframe: dict[Timeframe, tuple[PriceBar, ...]] = {}
        for timeframe in _REQUIRED_TIMEFRAMES:
            checked, bars = self._verify_analysis(timeframe, analyses[timeframe])
            verified[timeframe] = checked
            bars_by_timeframe[timeframe] = bars

        instruments = {item.features.instrument for item in verified.values()}
        timestamps = {self._utc(item.features.as_of_utc) for item in verified.values()}
        if len(instruments) != 1 or len(timestamps) != 1:
            raise ValueError("Agent 2 inputs must share one instrument and one as-of timestamp")
        instrument = next(iter(instruments))
        as_of_utc = next(iter(timestamps))
        if self._utc(now_utc) < as_of_utc:
            raise ValueError("now_utc cannot precede the Agent 2 data timestamp")
        if quote is not None and quote.instrument != instrument:
            raise ValueError("market quote instrument does not match Agent 2 features")

        technical = tuple(
            forecast_direction(verified[timeframe].features) for timeframe in _REQUIRED_TIMEFRAMES
        )
        statistical_service = StatisticalForecaster()
        statistical_items: list[StatisticalForecast] = []
        for timeframe in _REQUIRED_TIMEFRAMES:
            quality_status = verified[timeframe].features.values.get("data_quality_status")
            statistical_items.append(
                statistical_service.forecast(
                    instrument=instrument,
                    timeframe=timeframe,
                    bars=bars_by_timeframe[timeframe],
                    as_of_utc=as_of_utc,
                    horizon_bars=horizon_bars[timeframe],
                    data_quality_status=quality_status if isinstance(quality_status, str) else None,
                )
            )
        statistical = tuple(statistical_items)
        scenarios = tuple(
            self._scenario_forecaster.forecast(
                verified[timeframe].features,
                horizon_bars=horizon_bars[timeframe],
            )
            for timeframe in _REQUIRED_TIMEFRAMES
        )
        decision = decide_with_scenarios(technical, scenarios)
        warnings: list[str] = []
        narrative: DecisionNarrative | None = None
        if self._decision_explainer is not None:
            try:
                narrative = self._decision_explainer.explain(decision, technical, scenarios)
            except Exception:
                warnings.append("local_decision_explanation_unavailable")

        clock_now = self._clock()
        if clock_now.tzinfo is None or clock_now.utcoffset() != UTC.utcoffset(clock_now):
            raise ValueError("pipeline clock must return timezone-aware UTC")
        decision_time_utc = max(as_of_utc, self._utc(now_utc), self._utc(clock_now))

        if decision.action in (DecisionAction.BUY, DecisionAction.SELL) and quote is None:
            decision = replace(
                decision,
                action=DecisionAction.NO_TRADE,
                reason_codes=("current_quote_missing",),
                supporting_timeframes=(),
            )
            narrative = None
            warnings.append("current_quote_missing")

        proposal_features = verified[Timeframe.M15].features
        try:
            proposal = build_trade_decision(
                decision,
                correlation_id=correlation_id,
                now_utc=decision_time_utc,
                features=proposal_features,
                quote=quote,
                forecasts=technical,
                narrative=narrative,
                policy=self._proposal_policy,
            )
        except ValueError:
            decision = replace(
                decision,
                action=DecisionAction.NO_TRADE,
                reason_codes=("proposal_guard_rejected",),
                supporting_timeframes=(),
            )
            narrative = None
            warnings.append("proposal_guard_rejected")
            proposal = build_trade_decision(
                decision,
                correlation_id=correlation_id,
                now_utc=now_utc,
                features=proposal_features,
                forecasts=technical,
                policy=self._proposal_policy,
            )

        provenance = list(proposal.provenance)
        for timeframe in _REQUIRED_TIMEFRAMES:
            analysis = verified[timeframe]
            provenance.extend(
                (
                    f"source_snapshot:{timeframe.value}:{analysis.snapshot_id}",
                    f"feature_set:{timeframe.value}:{analysis.feature_set_id}",
                )
            )
        provenance.extend(f"scenario:{item.timeframe}:{item.model_version}" for item in scenarios)
        provenance.extend(
            f"statistical:{item.timeframe}:{item.model_version}" for item in statistical
        )
        proposal_data = proposal.model_dump(mode="python")
        proposal_data["provenance"] = tuple(provenance)
        proposal = TradeDecision.model_validate(proposal_data)

        target_time_utc = as_of_utc + timedelta(minutes=horizon_minutes)
        persisted_forecasts: list[PersistedForecast] = []
        with self._session.begin_nested():
            for index, timeframe in enumerate(_REQUIRED_TIMEFRAMES):
                analysis = verified[timeframe]
                persisted_forecasts.append(
                    self._forecast_repository.persist(
                        self._session,
                        instrument=instrument,
                        timeframe=timeframe,
                        forecast_kind="technical",
                        as_of_utc=as_of_utc,
                        target_time_utc=target_time_utc,
                        horizon_bars=horizon_bars[timeframe],
                        model_version=technical[index].model_version,
                        forecast_values=self._technical_payload(technical[index]),
                        feature_version=analysis.features.feature_version,
                        source_snapshot_id=analysis.snapshot_id,
                        source_feature_set_id=analysis.feature_set_id,
                    )
                )
                persisted_forecasts.append(
                    self._forecast_repository.persist(
                        self._session,
                        instrument=instrument,
                        timeframe=timeframe,
                        forecast_kind="scenario",
                        as_of_utc=as_of_utc,
                        target_time_utc=target_time_utc,
                        horizon_bars=horizon_bars[timeframe],
                        model_version=scenarios[index].model_version,
                        forecast_values=scenarios[index].model_dump(mode="json"),
                        feature_version=analysis.features.feature_version,
                        source_snapshot_id=analysis.snapshot_id,
                        source_feature_set_id=analysis.feature_set_id,
                    )
                )
                persisted_forecasts.append(
                    self._forecast_repository.persist(
                        self._session,
                        instrument=instrument,
                        timeframe=timeframe,
                        forecast_kind="statistical",
                        as_of_utc=as_of_utc,
                        target_time_utc=statistical[index].target_time_utc,
                        horizon_bars=horizon_bars[timeframe],
                        model_version=statistical[index].model_version,
                        forecast_values=self._statistical_payload(statistical[index]),
                        feature_version=analysis.features.feature_version,
                        source_snapshot_id=analysis.snapshot_id,
                        source_feature_set_id=analysis.feature_set_id,
                    )
                )
            persisted_proposal = self._proposal_repository.persist(self._session, proposal)

        return Agent05Agent06Run(
            instrument=instrument,
            as_of_utc=as_of_utc,
            decision_time_utc=decision_time_utc,
            target_time_utc=target_time_utc,
            technical_forecasts=technical,
            scenario_forecasts=scenarios,
            statistical_forecasts=statistical,
            decision=decision,
            narrative=narrative,
            proposal=proposal,
            persisted_forecasts=tuple(persisted_forecasts),
            persisted_proposal=persisted_proposal,
            warnings=tuple(warnings),
        )
