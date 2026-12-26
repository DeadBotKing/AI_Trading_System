"""Deterministic, fail-closed portfolio and position risk checks for Agent 8."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from app.core.safety import AccountSnapshot, DemoOnlyConfig, DemoOnlyGuard, SafetyViolation
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import DecisionAction
from app.domain.hashing import model_payload_sha256


def proposal_sha256(proposal: TradeDecision) -> str:
    """Hash the complete immutable proposal payload, including message identity."""
    return model_payload_sha256(proposal)


@dataclass(frozen=True, slots=True)
class RiskPolicy:
    max_risk_per_trade_fraction: Decimal = Decimal("0.0025")
    max_total_open_risk_fraction: Decimal = Decimal("0.01")
    max_instrument_open_risk_fraction: Decimal = Decimal("0.005")
    max_daily_loss_fraction: Decimal = Decimal("0.015")
    max_drawdown_fraction: Decimal = Decimal("0.05")
    min_reward_risk_ratio: Decimal = Decimal("1.5")
    max_open_positions: int = 5
    max_quote_age_seconds: int = 5
    max_contract_spec_age_seconds: int = 86400
    max_spread_ticks: Decimal = Decimal("3")
    max_margin_usage_fraction: Decimal = Decimal("0.8")
    approval_ttl_seconds: int = 30

    def __post_init__(self) -> None:
        fraction_fields = (
            ("max_risk_per_trade_fraction", self.max_risk_per_trade_fraction),
            ("max_total_open_risk_fraction", self.max_total_open_risk_fraction),
            ("max_instrument_open_risk_fraction", self.max_instrument_open_risk_fraction),
            ("max_daily_loss_fraction", self.max_daily_loss_fraction),
            ("max_drawdown_fraction", self.max_drawdown_fraction),
            ("min_reward_risk_ratio", self.min_reward_risk_ratio),
            ("max_spread_ticks", self.max_spread_ticks),
            ("max_margin_usage_fraction", self.max_margin_usage_fraction),
        )
        for field_name, value in fraction_fields:
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{field_name} must be a finite positive Decimal")
        for field_name, value in (
            ("max_risk_per_trade_fraction", self.max_risk_per_trade_fraction),
            ("max_total_open_risk_fraction", self.max_total_open_risk_fraction),
            ("max_instrument_open_risk_fraction", self.max_instrument_open_risk_fraction),
            ("max_daily_loss_fraction", self.max_daily_loss_fraction),
            ("max_drawdown_fraction", self.max_drawdown_fraction),
            ("max_margin_usage_fraction", self.max_margin_usage_fraction),
        ):
            if value > 1:
                raise ValueError(f"{field_name} must not exceed 1")
        if self.min_reward_risk_ratio < Decimal("1.0"):
            raise ValueError("min_reward_risk_ratio must be at least 1")
        if self.max_open_positions < 1:
            raise ValueError("max_open_positions must be positive")
        if min(self.max_quote_age_seconds, self.max_contract_spec_age_seconds) <= 0:
            raise ValueError("quote and contract metadata ages must be positive")
        if self.approval_ttl_seconds <= 0:
            raise ValueError("approval_ttl_seconds must be positive")


@dataclass(frozen=True, slots=True)
class BrokerContractSpec:
    """Broker tick/volume/margin values normalized to account currency."""

    instrument: str
    tick_size: Decimal
    tick_value_per_lot: Decimal
    tick_value_currency: str
    conversion_rate_to_account: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    margin_per_lot: Decimal
    commission_per_lot_round_turn: Decimal
    slippage_cost_per_lot: Decimal
    point: Decimal
    stops_level_points: int
    observed_at_utc: datetime


@dataclass(frozen=True, slots=True)
class RiskAccountState:
    account: AccountSnapshot
    equity: Decimal
    free_margin: Decimal
    daily_loss: Decimal
    peak_equity: Decimal
    open_risk: Decimal
    open_positions: int
    account_currency: str
    unprotected_positions: int = 0
    open_risk_by_instrument: tuple[tuple[str, Decimal], ...] = ()
    pending_orders: int = 0


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    approved: bool
    proposal_sha256: str
    reason_codes: tuple[str, ...]
    volume: Decimal | None
    risk_amount: Decimal | None
    reward_risk_ratio: Decimal | None
    required_margin: Decimal | None
    risk_budget: Decimal | None


def _utc(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() == UTC.utcoffset(value)


def _positive_decimal(value: Decimal) -> bool:
    return isinstance(value, Decimal) and value.is_finite() and value > 0


def _floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_DOWN) * step


def _tick_aligned(value: Decimal, tick_size: Decimal) -> bool:
    units = value / tick_size
    return units == units.to_integral_value()


class RiskEvaluator:
    """Evaluate demo-account exposure without placing or modifying an order."""

    def __init__(
        self,
        *,
        policy: RiskPolicy,
        demo_config: DemoOnlyConfig,
    ) -> None:
        self._policy = policy
        self._demo_config = demo_config

    def evaluate(
        self,
        proposal: TradeDecision,
        *,
        account: RiskAccountState,
        contract: BrokerContractSpec,
        quote: MarketQuote,
        now_utc: datetime,
    ) -> RiskAssessment:
        digest = proposal_sha256(proposal)
        reasons: list[str] = []

        if not _utc(now_utc):
            raise ValueError("now_utc must be UTC-aware")
        try:
            DemoOnlyGuard.validate(self._demo_config, account.account)
        except SafetyViolation as exc:
            reasons.append(f"demo_safety:{str(exc).lower().replace(' ', '_')}")

        if proposal.action not in (DecisionAction.BUY, DecisionAction.SELL):
            reasons.append("non_directional_proposal")
        if (
            proposal.entry_price is None
            or proposal.stop_loss is None
            or proposal.take_profit is None
        ):
            reasons.append("proposal_missing_price_levels")
        if proposal.expires_at_utc is None or proposal.expires_at_utc <= now_utc:
            reasons.append("proposal_expired_or_missing_expiry")
        if proposal.created_at_utc > now_utc:
            reasons.append("proposal_created_in_future")
        if proposal.instrument is None or proposal.instrument != contract.instrument:
            reasons.append("contract_instrument_mismatch")
        if proposal.instrument != quote.instrument:
            reasons.append("quote_instrument_mismatch")
        if proposal.data_as_of_utc is None or quote.observed_at_utc < proposal.data_as_of_utc:
            reasons.append("quote_older_than_proposal_data")
        if not _utc(quote.observed_at_utc):
            reasons.append("quote_timestamp_not_utc")
        elif quote.observed_at_utc > now_utc:
            reasons.append("quote_from_future")
        elif now_utc - quote.observed_at_utc > timedelta(
            seconds=self._policy.max_quote_age_seconds
        ):
            reasons.append("quote_stale")
        if not _utc(contract.observed_at_utc):
            reasons.append("contract_metadata_timestamp_not_utc")
        elif contract.observed_at_utc > now_utc:
            reasons.append("contract_metadata_from_future")
        elif now_utc - contract.observed_at_utc > timedelta(
            seconds=self._policy.max_contract_spec_age_seconds
        ):
            reasons.append("contract_metadata_stale")

        account_values = (
            account.equity,
            account.free_margin,
            account.peak_equity,
        )
        if not all(_positive_decimal(value) for value in account_values):
            reasons.append("invalid_account_equity_or_margin")
        if (
            not isinstance(account.daily_loss, Decimal)
            or not account.daily_loss.is_finite()
            or account.daily_loss < 0
            or not isinstance(account.open_risk, Decimal)
            or not account.open_risk.is_finite()
            or account.open_risk < 0
            or account.open_positions < 0
            or account.unprotected_positions < 0
        ):
            reasons.append("invalid_portfolio_snapshot")
        instrument_risk_entries_valid = all(
            isinstance(instrument, str) and instrument.strip() and _positive_decimal(risk)
            for instrument, risk in account.open_risk_by_instrument
        )
        if not instrument_risk_entries_valid:
            reasons.append("invalid_portfolio_snapshot")
        if (
            account.open_positions > 0 or account.open_risk > 0
        ) and not account.open_risk_by_instrument:
            reasons.append("instrument_risk_snapshot_missing")
        if instrument_risk_entries_valid and account.open_risk_by_instrument:
            if (
                sum((risk for _, risk in account.open_risk_by_instrument), Decimal(0))
                != account.open_risk
            ):
                reasons.append("instrument_risk_snapshot_mismatch")
        if account.unprotected_positions > 0:
            reasons.append("unprotected_open_positions")
        if not account.account_currency.strip():
            reasons.append("account_currency_missing")

        spec_values = (
            contract.tick_size,
            contract.tick_value_per_lot,
            contract.conversion_rate_to_account,
            contract.volume_min,
            contract.volume_max,
            contract.volume_step,
            contract.margin_per_lot,
            contract.point,
        )
        if not all(_positive_decimal(value) for value in spec_values):
            reasons.append("invalid_broker_contract_spec")
        if (
            not isinstance(contract.commission_per_lot_round_turn, Decimal)
            or not contract.commission_per_lot_round_turn.is_finite()
            or contract.commission_per_lot_round_turn < 0
            or not isinstance(contract.slippage_cost_per_lot, Decimal)
            or not contract.slippage_cost_per_lot.is_finite()
            or contract.slippage_cost_per_lot < 0
            or contract.stops_level_points < 0
        ):
            reasons.append("invalid_broker_cost_or_stop_metadata")
        if all(
            _positive_decimal(value)
            for value in (contract.volume_min, contract.volume_max, contract.volume_step)
        ) and (
            contract.volume_min > contract.volume_max
            or contract.volume_min % contract.volume_step != 0
        ):
            reasons.append("invalid_broker_volume_limits")
        if (
            contract.tick_value_currency == account.account_currency
            and contract.conversion_rate_to_account != Decimal("1")
        ):
            reasons.append("unnecessary_currency_conversion_rate")
        if not contract.tick_value_currency.strip():
            reasons.append("tick_value_currency_missing")

        if reasons:
            return RiskAssessment(
                False, digest, tuple(dict.fromkeys(reasons)), None, None, None, None, None
            )

        # The preceding guards narrow all optional proposal levels and validate decimals.
        assert proposal.entry_price is not None
        assert proposal.stop_loss is not None
        assert proposal.take_profit is not None
        assert proposal.expires_at_utc is not None
        assert _positive_decimal(contract.tick_size)
        assert _positive_decimal(contract.tick_value_per_lot)
        assert _positive_decimal(contract.conversion_rate_to_account)
        assert _positive_decimal(contract.volume_step)
        assert _positive_decimal(contract.margin_per_lot)

        if account.peak_equity < account.equity:
            reasons.append("peak_equity_below_current_equity")
        else:
            drawdown = (account.peak_equity - account.equity) / account.peak_equity
            if drawdown >= self._policy.max_drawdown_fraction:
                reasons.append("maximum_drawdown_reached")
        if account.daily_loss / account.equity >= self._policy.max_daily_loss_fraction:
            reasons.append("daily_loss_limit_reached")
        if (
            not isinstance(account.pending_orders, int)
            or isinstance(account.pending_orders, bool)
            or account.pending_orders < 0
        ):
            reasons.append("invalid_pending_order_count")
            pending_order_count = 0
        else:
            pending_order_count = account.pending_orders
            if pending_order_count > 0:
                reasons.append("pending_orders_present")
        if account.open_positions + pending_order_count >= self._policy.max_open_positions:
            reasons.append("maximum_open_positions_reached")

        spread_ticks = (quote.ask - quote.bid) / contract.tick_size
        if spread_ticks > self._policy.max_spread_ticks:
            reasons.append("spread_limit_exceeded")
        expected_entry = quote.ask if proposal.action is DecisionAction.BUY else quote.bid
        if abs(proposal.entry_price - expected_entry) > contract.tick_size:
            reasons.append("proposal_entry_price_moved")
        if not all(
            _tick_aligned(price, contract.tick_size)
            for price in (proposal.entry_price, proposal.stop_loss, proposal.take_profit)
        ):
            reasons.append("proposal_price_not_tick_aligned")

        stop_distance = abs(proposal.entry_price - proposal.stop_loss)
        target_distance = abs(proposal.take_profit - proposal.entry_price)
        minimum_stop_distance = contract.point * Decimal(contract.stops_level_points)
        if stop_distance < minimum_stop_distance:
            reasons.append("stop_distance_below_broker_minimum")

        if reasons:
            return RiskAssessment(
                False, digest, tuple(dict.fromkeys(reasons)), None, None, None, None, None
            )

        tick_value = contract.tick_value_per_lot * contract.conversion_rate_to_account
        round_turn_cost = contract.commission_per_lot_round_turn + contract.slippage_cost_per_lot
        stop_ticks = stop_distance / contract.tick_size
        target_ticks = target_distance / contract.tick_size
        risk_per_lot = stop_ticks * tick_value + round_turn_cost
        reward_per_lot = target_ticks * tick_value - round_turn_cost
        if risk_per_lot <= 0 or reward_per_lot <= 0:
            return RiskAssessment(
                False,
                digest,
                ("non_positive_net_reward_or_risk",),
                None,
                None,
                None,
                None,
                None,
            )
        reward_risk = reward_per_lot / risk_per_lot
        if reward_risk < self._policy.min_reward_risk_ratio:
            return RiskAssessment(
                False,
                digest,
                ("minimum_reward_risk_not_met",),
                None,
                None,
                reward_risk,
                None,
                None,
            )

        trade_budget = account.equity * self._policy.max_risk_per_trade_fraction
        portfolio_budget = (
            account.equity * self._policy.max_total_open_risk_fraction - account.open_risk
        )
        instrument_open_risk = sum(
            (
                risk
                for instrument, risk in account.open_risk_by_instrument
                if instrument == proposal.instrument
            ),
            Decimal(0),
        )
        instrument_budget = (
            account.equity * self._policy.max_instrument_open_risk_fraction - instrument_open_risk
        )
        if portfolio_budget <= 0:
            return RiskAssessment(
                False,
                digest,
                ("portfolio_open_risk_limit_reached",),
                None,
                None,
                reward_risk,
                None,
                portfolio_budget,
            )
        if instrument_budget <= 0:
            return RiskAssessment(
                False,
                digest,
                ("instrument_open_risk_limit_reached",),
                None,
                None,
                reward_risk,
                None,
                instrument_budget,
            )
        risk_budget = min(trade_budget, portfolio_budget, instrument_budget)
        if risk_budget <= 0:
            return RiskAssessment(
                False,
                digest,
                ("portfolio_open_risk_limit_reached",),
                None,
                None,
                reward_risk,
                None,
                risk_budget,
            )

        risk_volume = _floor_to_step(risk_budget / risk_per_lot, contract.volume_step)
        margin_capacity = (
            account.free_margin * self._policy.max_margin_usage_fraction
        ) / contract.margin_per_lot
        margin_volume = _floor_to_step(margin_capacity, contract.volume_step)
        volume = min(risk_volume, margin_volume, contract.volume_max)
        if volume < contract.volume_min:
            return RiskAssessment(
                False,
                digest,
                ("minimum_volume_exceeds_risk_or_margin_budget",),
                None,
                None,
                reward_risk,
                None,
                risk_budget,
            )

        actual_risk = volume * risk_per_lot
        required_margin = volume * contract.margin_per_lot
        if account.open_risk + actual_risk > (
            account.equity * self._policy.max_total_open_risk_fraction
        ):
            return RiskAssessment(
                False,
                digest,
                ("portfolio_open_risk_limit_reached",),
                None,
                None,
                reward_risk,
                None,
                risk_budget,
            )
        if instrument_open_risk + actual_risk > (
            account.equity * self._policy.max_instrument_open_risk_fraction
        ):
            return RiskAssessment(
                False,
                digest,
                ("instrument_open_risk_limit_reached",),
                None,
                None,
                reward_risk,
                None,
                risk_budget,
            )
        return RiskAssessment(
            True,
            digest,
            (),
            volume,
            actual_risk,
            reward_risk,
            required_margin,
            risk_budget,
        )
