"""Build a point-in-time Agent 8 account and open-risk snapshot from MT5."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.mt5.client import Mt5AccountMetrics, Mt5OrderSnapshot, Mt5PositionSnapshot
from app.agents.agent_08_risk_portfolio.risk import BrokerContractSpec, RiskAccountState
from app.core.safety import AccountSnapshot
from app.data.models import AuditEvent, DailyRiskState


class RiskSnapshotError(ValueError):
    """The live MT5 account snapshot is incomplete or inconsistent."""


class RiskAccountStateBuilder:
    """Persist daily equity peaks and derive open risk from every protected position."""

    def __init__(
        self,
        *,
        max_metrics_age_seconds: int = 5,
        max_daily_baseline_gap_hours: int = 72,
    ) -> None:
        if max_metrics_age_seconds <= 0 or max_daily_baseline_gap_hours <= 0:
            raise ValueError("risk snapshot age limits must be positive")
        self._max_metrics_age = max_metrics_age_seconds
        self._max_daily_baseline_gap = timedelta(hours=max_daily_baseline_gap_hours)

    def build(
        self,
        session: Session,
        account: AccountSnapshot,
        metrics: Mt5AccountMetrics,
        positions: tuple[Mt5PositionSnapshot, ...],
        contract_specs: dict[str, BrokerContractSpec],
        *,
        now_utc: datetime,
        orders: tuple[Mt5OrderSnapshot, ...] = (),
        initial_daily_opening_equity: Decimal | None = None,
        initial_daily_opening_equity_source: str | None = None,
    ) -> RiskAccountState:
        if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
            raise ValueError("now_utc must be UTC-aware")
        if (
            not account.connected
            or account.login is None
            or account.server is None
            or account.login != metrics.login
            or account.server != metrics.server
        ):
            raise RiskSnapshotError("MT5 account identity does not match financial metrics")
        if metrics.observed_at_utc.tzinfo is None:
            raise RiskSnapshotError("account metrics timestamp must be timezone-aware")
        metrics_time = metrics.observed_at_utc.astimezone(UTC)
        if (
            metrics_time > now_utc
            or (now_utc - metrics_time).total_seconds() > self._max_metrics_age
        ):
            raise RiskSnapshotError("account financial metrics are stale or future-dated")
        if (
            metrics.equity <= 0
            or metrics.balance <= 0
            or metrics.free_margin < 0
            or not metrics.currency.strip()
        ):
            raise RiskSnapshotError("account equity, free margin or currency is invalid")

        trading_date: date = now_utc.date()
        state = session.scalar(
            select(DailyRiskState)
            .where(
                DailyRiskState.account_login == str(account.login),
                DailyRiskState.account_server == account.server,
                DailyRiskState.trading_date == trading_date,
            )
            .with_for_update()
        )
        if state is not None and (
            initial_daily_opening_equity is not None
            or initial_daily_opening_equity_source is not None
        ):
            raise RiskSnapshotError("cannot override a persisted daily opening equity baseline")
        if state is None:
            prior_state = session.scalar(
                select(DailyRiskState)
                .where(
                    DailyRiskState.account_login == str(account.login),
                    DailyRiskState.account_server == account.server,
                    DailyRiskState.trading_date < trading_date,
                )
                .order_by(DailyRiskState.trading_date.desc())
                .limit(1)
                .with_for_update()
            )
            if prior_state is None:
                if (
                    initial_daily_opening_equity is None
                    or initial_daily_opening_equity_source is None
                ):
                    raise RiskSnapshotError(
                        "initial daily opening equity baseline and source are required "
                        "for first initialization"
                    )
                if (
                    not isinstance(initial_daily_opening_equity_source, str)
                    or not initial_daily_opening_equity_source.strip()
                    or len(initial_daily_opening_equity_source) > 64
                ):
                    raise RiskSnapshotError("initial daily opening equity source is invalid")
                if (
                    not isinstance(initial_daily_opening_equity, Decimal)
                    or not initial_daily_opening_equity.is_finite()
                    or initial_daily_opening_equity <= 0
                ):
                    raise RiskSnapshotError("initial daily opening equity baseline is invalid")
                opening_equity = initial_daily_opening_equity
                peak_equity = max(initial_daily_opening_equity, metrics.equity)
            else:
                if (
                    initial_daily_opening_equity is not None
                    or initial_daily_opening_equity_source is not None
                ):
                    raise RiskSnapshotError(
                        "cannot override a persisted daily opening equity baseline"
                    )
                prior_updated = prior_state.updated_at_utc
                if prior_updated.tzinfo is None:
                    prior_updated = prior_updated.replace(tzinfo=UTC)
                else:
                    prior_updated = prior_updated.astimezone(UTC)
                baseline_gap = now_utc - prior_updated
                if baseline_gap < timedelta(0) or baseline_gap > self._max_daily_baseline_gap:
                    raise RiskSnapshotError("previous daily equity baseline is too old")
                if prior_state.last_equity <= 0 or prior_state.peak_equity <= 0:
                    raise RiskSnapshotError("previous daily equity baseline is invalid")
                opening_equity = prior_state.last_equity
                peak_equity = max(prior_state.peak_equity, metrics.equity)
            state = DailyRiskState(
                account_login=str(account.login),
                account_server=account.server,
                trading_date=trading_date,
                opening_balance=metrics.balance,
                opening_equity=opening_equity,
                peak_equity=peak_equity,
                last_equity=metrics.equity,
                updated_at_utc=now_utc,
            )
            session.add(state)
            if prior_state is None:
                session.add(
                    AuditEvent(
                        actor="agent_08_risk_portfolio",
                        event_type="DAILY_RISK_BASELINE_INITIALIZED",
                        correlation_id=None,
                        occurred_at_utc=now_utc,
                        payload={
                            "account_login": str(account.login),
                            "account_server": account.server,
                            "trading_date": trading_date.isoformat(),
                            "opening_equity": str(opening_equity),
                            "source": initial_daily_opening_equity_source,
                        },
                    )
                )
            session.flush()
        else:
            if state.opening_equity <= 0 or state.opening_balance <= 0 or state.last_equity <= 0:
                raise RiskSnapshotError("persisted daily equity baseline is invalid")
            state.peak_equity = max(state.peak_equity, metrics.equity)
            state.last_equity = metrics.equity
            state.updated_at_utc = now_utc
            session.flush()

        open_risk = Decimal("0")
        open_risk_by_instrument: dict[str, Decimal] = {}
        unprotected_positions = 0
        for position in positions:
            spec = contract_specs.get(position.symbol)
            if (
                spec is None
                or position.side not in {"BUY", "SELL"}
                or position.stop_loss is None
                or position.stop_loss <= 0
                or not position.volume.is_finite()
                or position.volume <= 0
                or spec.instrument != position.symbol
                or not spec.tick_size.is_finite()
                or spec.tick_size <= 0
                or not spec.tick_value_per_lot.is_finite()
                or spec.tick_value_per_lot <= 0
                or not spec.conversion_rate_to_account.is_finite()
                or spec.conversion_rate_to_account <= 0
                or not spec.volume_step.is_finite()
                or spec.volume_step <= 0
                or spec.commission_per_lot_round_turn < 0
                or spec.slippage_cost_per_lot < 0
                or not spec.observed_at_utc.tzinfo
                or spec.observed_at_utc > now_utc
                or now_utc - spec.observed_at_utc.astimezone(UTC) > timedelta(days=1)
                or not position.price_current.is_finite()
                or position.price_current <= 0
                or (
                    spec.tick_value_currency == metrics.currency
                    and spec.conversion_rate_to_account != Decimal("1")
                )
            ):
                unprotected_positions += 1
                continue
            if position.side == "BUY" and position.stop_loss >= position.price_current:
                unprotected_positions += 1
                continue
            if position.side == "SELL" and position.stop_loss <= position.price_current:
                unprotected_positions += 1
                continue
            distance_ticks = abs(position.price_current - position.stop_loss) / spec.tick_size
            tick_value = spec.tick_value_per_lot * spec.conversion_rate_to_account
            risk_per_lot = (
                distance_ticks * tick_value
                + spec.commission_per_lot_round_turn
                + spec.slippage_cost_per_lot
            )
            if not risk_per_lot.is_finite() or risk_per_lot <= 0:
                unprotected_positions += 1
                continue
            position_risk = risk_per_lot * position.volume
            open_risk += position_risk
            open_risk_by_instrument[position.symbol] = (
                open_risk_by_instrument.get(position.symbol, Decimal("0")) + position_risk
            )

        daily_loss = max(Decimal("0"), state.opening_equity - metrics.equity)
        return RiskAccountState(
            account=account,
            equity=metrics.equity,
            free_margin=metrics.free_margin,
            daily_loss=daily_loss,
            peak_equity=state.peak_equity,
            open_risk=open_risk,
            open_positions=len(positions),
            account_currency=metrics.currency,
            unprotected_positions=unprotected_positions,
            open_risk_by_instrument=tuple(sorted(open_risk_by_instrument.items())),
            pending_orders=len(orders),
        )
