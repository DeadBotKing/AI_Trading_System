"""Tests for persistent daily risk state and open-position exposure calculation."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.adapters.mt5.client import Mt5AccountMetrics, Mt5OrderSnapshot, Mt5PositionSnapshot
from app.agents.agent_08_risk_portfolio.account_state import (
    RiskAccountStateBuilder,
    RiskSnapshotError,
)
from app.agents.agent_08_risk_portfolio.risk import BrokerContractSpec, RiskEvaluator, RiskPolicy
from app.core.safety import AccountSnapshot, DemoOnlyConfig
from app.data.models import AuditEvent, Base, DailyRiskState
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import AccountTradeMode, DecisionAction, TradeMode
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
ACCOUNT = AccountSnapshot(True, 123456, "Broker-Demo", AccountTradeMode.DEMO, True)


def _metrics(
    *,
    equity: Decimal = Decimal("10000"),
    balance: Decimal = Decimal("10000"),
    observed: datetime = NOW,
) -> Mt5AccountMetrics:
    return Mt5AccountMetrics(
        login=123456,
        server="Broker-Demo",
        currency="USD",
        balance=balance,
        equity=equity,
        margin=Decimal("100"),
        free_margin=Decimal("5000"),
        margin_level=Decimal("10000"),
        floating_profit=Decimal("0"),
        leverage=100,
        observed_at_utc=observed,
    )


def _position(*, stop_loss: Decimal | None = Decimal("1.095")) -> Mt5PositionSnapshot:
    return Mt5PositionSnapshot(
        ticket=1001,
        symbol="EURUSD",
        side="BUY",
        volume=Decimal("0.1"),
        price_open=Decimal("1.1000"),
        price_current=Decimal("1.1010"),
        stop_loss=stop_loss,
        take_profit=Decimal("1.1100"),
        profit=Decimal("10"),
        swap=Decimal("0"),
        commission=Decimal("0"),
        opened_at_utc=NOW - timedelta(hours=1),
        magic=7,
        comment="existing-position",
    )


def _spec() -> BrokerContractSpec:
    return BrokerContractSpec(
        instrument="EURUSD",
        tick_size=Decimal("0.0001"),
        tick_value_per_lot=Decimal("10"),
        tick_value_currency="USD",
        conversion_rate_to_account=Decimal("1"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        margin_per_lot=Decimal("1000"),
        commission_per_lot_round_turn=Decimal("7"),
        slippage_cost_per_lot=Decimal("3"),
        point=Decimal("0.00001"),
        stops_level_points=10,
        observed_at_utc=NOW,
    )


def test_agent_8_builds_open_risk_and_persists_daily_equity_peak() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    builder = RiskAccountStateBuilder()
    with Session(engine) as session:
        first = builder.build(
            session,
            ACCOUNT,
            _metrics(),
            (_position(),),
            {"EURUSD": _spec()},
            now_utc=NOW,
            orders=(),
            initial_daily_opening_equity=Decimal("10000"),
            initial_daily_opening_equity_source="operator_verified",
        )
        session.commit()
        assert first.open_risk == Decimal("61.00")
        assert first.open_risk_by_instrument == (("EURUSD", Decimal("61.00")),)
        assert first.daily_loss == Decimal("0")
        assert first.peak_equity == Decimal("10000")
        assert first.unprotected_positions == 0

        second = RiskAccountStateBuilder().build(
            session,
            ACCOUNT,
            _metrics(
                equity=Decimal("9800"),
                balance=Decimal("9800"),
                observed=NOW + timedelta(seconds=1),
            ),
            (_position(),),
            {"EURUSD": _spec()},
            now_utc=NOW + timedelta(seconds=1),
            orders=(),
        )
        session.commit()
        assert second.daily_loss == Decimal("200")
        assert second.peak_equity == Decimal("10000")
        assert len(session.scalars(select(DailyRiskState)).all()) == 1
    engine.dispose()


def test_agent_8_marks_missing_or_invalid_position_stops_as_unprotected() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        state = RiskAccountStateBuilder().build(
            session,
            ACCOUNT,
            _metrics(),
            (_position(stop_loss=None),),
            {"EURUSD": _spec()},
            now_utc=NOW,
            orders=(),
            initial_daily_opening_equity=Decimal("10000"),
            initial_daily_opening_equity_source="operator_verified",
        )
        session.commit()
        assert state.unprotected_positions == 1
        config = DemoOnlyConfig(
            trading_mode=TradeMode.DEMO,
            live_trading_enabled=False,
            kill_switch_active=False,
            expected_demo_login=123456,
            expected_demo_server="Broker-Demo",
        )
        proposal = TradeDecision(
            message_id="risk-snapshot-proposal",
            correlation_id="risk-snapshot-cycle",
            created_at_utc=NOW,
            data_as_of_utc=NOW,
            instrument="EURUSD",
            model_version="test-model",
            strategy_version="atr-levels-v1",
            action=DecisionAction.BUY,
            thesis="Fixture directional proposal.",
            entry_price=Decimal("1.1002"),
            stop_loss=Decimal("1.0987"),
            take_profit=Decimal("1.1032"),
            expires_at_utc=NOW + timedelta(seconds=60),
        )
        quote = MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.1000"),
            ask=Decimal("1.1002"),
            observed_at_utc=NOW,
            source="MT5-demo",
        )
        result = RiskEvaluator(policy=RiskPolicy(), demo_config=config).evaluate(
            proposal,
            account=state,
            contract=_spec(),
            quote=quote,
            now_utc=NOW,
        )
        assert state.open_positions == 1
        assert result.approved is False
        assert "unprotected_open_positions" in result.reason_codes
    engine.dispose()


def test_agent_8_rejects_mismatched_account_and_stale_metrics() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    builder = RiskAccountStateBuilder()
    with Session(engine) as session:
        wrong = AccountSnapshot(True, 999999, "Broker-Demo", AccountTradeMode.DEMO, True)
        with pytest.raises(RiskSnapshotError, match="identity"):
            builder.build(
                session,
                wrong,
                _metrics(),
                (),
                {},
                now_utc=NOW,
                orders=(),
            )
        with pytest.raises(RiskSnapshotError, match="stale"):
            builder.build(
                session,
                ACCOUNT,
                _metrics(observed=NOW - timedelta(seconds=10)),
                (),
                {},
                now_utc=NOW,
                orders=(),
            )
    engine.dispose()


def test_agent_8_resets_daily_equity_baseline_on_new_utc_day() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    builder = RiskAccountStateBuilder()
    next_day = NOW + timedelta(days=1)
    with Session(engine) as session:
        first = builder.build(
            session,
            ACCOUNT,
            _metrics(),
            (),
            {},
            now_utc=NOW,
            orders=(),
            initial_daily_opening_equity=Decimal("10000"),
            initial_daily_opening_equity_source="operator_verified",
        )
        second = builder.build(
            session,
            ACCOUNT,
            _metrics(equity=Decimal("10000"), balance=Decimal("10000"), observed=next_day),
            (),
            {},
            now_utc=next_day,
            orders=(),
        )
        session.commit()
        assert first.daily_loss == Decimal("0")
        assert second.daily_loss == Decimal("0")
        assert second.peak_equity == Decimal("10000")
        assert len(session.scalars(select(DailyRiskState)).all()) == 2
    engine.dispose()


def test_agent_8_requires_explicit_daily_opening_equity_on_first_initialization() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(RiskSnapshotError, match="initial daily opening equity baseline"):
            RiskAccountStateBuilder().build(
                session,
                ACCOUNT,
                _metrics(equity=Decimal("9800")),
                (),
                {},
                now_utc=NOW,
                orders=(),
            )
        with pytest.raises(RiskSnapshotError, match="baseline and source are required"):
            RiskAccountStateBuilder().build(
                session,
                ACCOUNT,
                _metrics(equity=Decimal("9800")),
                (),
                {},
                now_utc=NOW,
                orders=(),
                initial_daily_opening_equity=Decimal("10000"),
            )
        seeded = RiskAccountStateBuilder().build(
            session,
            ACCOUNT,
            _metrics(equity=Decimal("9800")),
            (),
            {},
            now_utc=NOW,
            orders=(),
            initial_daily_opening_equity=Decimal("10000"),
            initial_daily_opening_equity_source="operator_verified",
        )
        session.commit()
        assert seeded.daily_loss == Decimal("200")
        baseline_event = session.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "DAILY_RISK_BASELINE_INITIALIZED")
        ).one()
        assert baseline_event.payload["opening_equity"] == "10000"
        assert baseline_event.payload["source"] == "operator_verified"

        restarted = RiskAccountStateBuilder().build(
            session,
            ACCOUNT,
            _metrics(equity=Decimal("9700"), observed=NOW + timedelta(seconds=1)),
            (),
            {},
            now_utc=NOW + timedelta(seconds=1),
            orders=(),
        )
        session.commit()
        assert restarted.daily_loss == Decimal("300")
    engine.dispose()


def test_agent_8_rejects_invalid_initial_daily_equity_seed() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(RiskSnapshotError, match="baseline is invalid"):
            RiskAccountStateBuilder().build(
                session,
                ACCOUNT,
                _metrics(),
                (),
                {},
                now_utc=NOW,
                orders=(),
                initial_daily_opening_equity=Decimal("0"),
                initial_daily_opening_equity_source="operator_verified",
            )
    engine.dispose()


def test_agent_8_counts_pending_orders_and_blocks_new_entries() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    pending_order = Mt5OrderSnapshot(
        ticket=2001,
        symbol="EURUSD",
        order_type=2,
        volume_initial=Decimal("0.1"),
        volume_current=Decimal("0.1"),
        price_open=Decimal("1.0990"),
        stop_loss=Decimal("1.0980"),
        take_profit=Decimal("1.1020"),
        setup_at_utc=NOW - timedelta(minutes=1),
        magic=7,
        comment="pending-entry",
    )
    with Session(engine) as session:
        state = RiskAccountStateBuilder().build(
            session,
            ACCOUNT,
            _metrics(),
            (),
            {},
            now_utc=NOW,
            orders=(pending_order,),
            initial_daily_opening_equity=Decimal("10000"),
            initial_daily_opening_equity_source="operator_verified",
        )
        session.commit()

        assert state.open_positions == 0
        assert state.pending_orders == 1
        config = DemoOnlyConfig(
            trading_mode=TradeMode.DEMO,
            live_trading_enabled=False,
            kill_switch_active=False,
            expected_demo_login=123456,
            expected_demo_server="Broker-Demo",
        )
        proposal = TradeDecision(
            message_id="pending-order-proposal",
            correlation_id="pending-order-cycle",
            created_at_utc=NOW,
            data_as_of_utc=NOW,
            instrument="EURUSD",
            model_version="test-model",
            strategy_version="atr-levels-v1",
            action=DecisionAction.BUY,
            thesis="Fixture directional proposal.",
            entry_price=Decimal("1.1002"),
            stop_loss=Decimal("1.0987"),
            take_profit=Decimal("1.1032"),
            expires_at_utc=NOW + timedelta(seconds=60),
        )
        quote = MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.1000"),
            ask=Decimal("1.1002"),
            observed_at_utc=NOW,
            source="MT5-demo",
        )
        result = RiskEvaluator(policy=RiskPolicy(), demo_config=config).evaluate(
            proposal,
            account=state,
            contract=_spec(),
            quote=quote,
            now_utc=NOW,
        )
        assert result.approved is False
        assert "pending_orders_present" in result.reason_codes
    engine.dispose()
