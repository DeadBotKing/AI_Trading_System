"""Build non-executable Agent 6 trade proposals from confirmed decisions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
from app.agents.agent_05_forecasting.baseline import ForecastResult
from app.agents.agent_06_decision.engine import DecisionResult
from app.agents.agent_06_decision.local_assessment import DecisionNarrative
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import DecisionAction


@dataclass(frozen=True, slots=True)
class ProposalPolicy:
    """Explicit, versioned ATR price-level assumptions for the first proposal policy."""

    stop_atr_multiple: Decimal = Decimal("1.5")
    reward_risk_ratio: Decimal = Decimal("2.0")
    max_spread_atr_ratio: Decimal = Decimal("0.25")
    max_quote_age_seconds: int = 5
    expiry_seconds: int = 60
    strategy_version: str = "atr-levels-v1"

    def __post_init__(self) -> None:
        decimal_fields = (
            ("stop_atr_multiple", self.stop_atr_multiple),
            ("reward_risk_ratio", self.reward_risk_ratio),
            ("max_spread_atr_ratio", self.max_spread_atr_ratio),
        )
        for field_name, value in decimal_fields:
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{field_name} must be a finite positive Decimal")
        if self.reward_risk_ratio < Decimal("1.5"):
            raise ValueError("reward_risk_ratio must be at least 1.5")
        if self.max_quote_age_seconds <= 0 or self.expiry_seconds <= 0:
            raise ValueError("quote age and proposal expiry must be positive")
        if not self.strategy_version.strip():
            raise ValueError("strategy_version must not be empty")


def build_trade_decision(
    decision: DecisionResult,
    *,
    correlation_id: str,
    now_utc: datetime,
    features: QuantFeatureSet | None = None,
    quote: MarketQuote | None = None,
    forecasts: Sequence[ForecastResult] = (),
    narrative: DecisionNarrative | None = None,
    policy: ProposalPolicy = ProposalPolicy(),
) -> TradeDecision:
    """Create an expiring proposal; never approves risk or submits an order."""
    if not correlation_id.strip() or len(correlation_id) > 128:
        raise ValueError("correlation_id must contain 1..128 characters")
    if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
        raise ValueError("now_utc must be UTC-aware")
    if narrative is not None and narrative.action is not decision.action:
        raise ValueError("narrative action conflicts with deterministic decision")
    if forecasts and any(
        item.instrument != decision.instrument or item.as_of_utc != decision.as_of_utc
        for item in forecasts
    ):
        raise ValueError("forecast provenance must match decision instrument and timestamp")
    if features is not None and any(
        item.source_feature_version != features.feature_version for item in forecasts
    ):
        raise ValueError("forecast feature version must match proposal features")

    model_versions = tuple(dict.fromkeys(item.model_version for item in forecasts))
    model_version = ",".join(model_versions)[:128] if model_versions else "deterministic-consensus"
    provenance = [f"decision:{decision.decision_version}"]
    if features is not None:
        provenance.append(f"features:{features.feature_version}")
    provenance.extend(f"forecast:{item.timeframe}:{item.model_version}" for item in forecasts)

    thesis = (
        narrative.thesis
        if narrative is not None
        else (
            f"{decision.action.value}: "
            f"{', '.join(decision.reason_codes) or 'no directional consensus'}."
        )
    )
    invalidation = narrative.invalidation_conditions if narrative is not None else ()
    if narrative is not None:
        provenance.extend(f"narrative-evidence:{item}" for item in narrative.evidence)
    common = {
        "message_id": str(uuid4()),
        "correlation_id": correlation_id,
        "created_at_utc": now_utc,
        "instrument": decision.instrument or None,
        "data_as_of_utc": decision.as_of_utc,
        "model_version": model_version,
        "strategy_version": policy.strategy_version,
        "provenance": tuple(provenance),
        "warnings": (),
        "thesis": thesis,
        "invalidation_conditions": invalidation,
    }

    if decision.action not in (DecisionAction.BUY, DecisionAction.SELL):
        return TradeDecision.model_validate({"action": decision.action, **common})

    if features is None or quote is None:
        raise ValueError("directional proposal requires current features and a market quote")
    if decision.as_of_utc is None or features.as_of_utc != decision.as_of_utc:
        raise ValueError("decision and feature timestamps must match")
    if features.instrument != decision.instrument or quote.instrument != decision.instrument:
        raise ValueError("decision, feature and quote instruments must match")
    if features.warnings:
        raise ValueError("feature warnings prevent directional proposal creation")
    atr = features.values.get("atr_14")
    if not isinstance(atr, Decimal) or not atr.is_finite() or atr <= 0:
        raise ValueError("a finite positive ATR is required")
    if quote.observed_at_utc < decision.as_of_utc:
        raise ValueError("quote must be observed at or after the decision data timestamp")
    if quote.observed_at_utc > now_utc:
        raise ValueError("future quotes are not permitted")
    if now_utc - quote.observed_at_utc > timedelta(seconds=policy.max_quote_age_seconds):
        raise ValueError("market quote is stale")
    if quote.ask - quote.bid > atr * policy.max_spread_atr_ratio:
        raise ValueError("quote spread exceeds the configured ATR ratio")

    entry = quote.ask if decision.action is DecisionAction.BUY else quote.bid
    stop_distance = atr * policy.stop_atr_multiple
    target_distance = stop_distance * policy.reward_risk_ratio
    if decision.action is DecisionAction.BUY:
        stop_loss = entry - stop_distance
        take_profit = entry + target_distance
    else:
        stop_loss = entry + stop_distance
        take_profit = entry - target_distance
    if min(entry, stop_loss, take_profit) <= 0:
        raise ValueError("calculated proposal prices must be positive")

    expires_at = now_utc + timedelta(seconds=policy.expiry_seconds)
    provenance.append(f"quote:{quote.source}:{quote.observed_at_utc.isoformat()}")
    thesis = (
        narrative.thesis
        if narrative is not None
        else (
            f"{decision.action.value} consensus on "
            f"{', '.join(decision.supporting_timeframes)}; "
            f"levels use {policy.stop_atr_multiple} ATR stop and "
            f"{policy.reward_risk_ratio}:1 reward/risk."
        )
    )
    invalidation = (
        narrative.invalidation_conditions
        if narrative is not None
        else ("Supporting multi-timeframe directional consensus is no longer valid.",)
    )
    return TradeDecision.model_validate(
        {
            "action": decision.action,
            **common,
            "provenance": tuple(provenance),
            "thesis": thesis,
            "invalidation_conditions": invalidation,
            "entry_price": entry,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "expires_at_utc": expires_at,
        }
    )
