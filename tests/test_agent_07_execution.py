"""Tests for Agent 7 token consumption, audit and no-retry behavior."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.adapters.mt5.execution import Mt5ExecutionResult, Mt5ExecutionUnknown, Mt5OrderRejected
from app.agents.agent_07_execution.service import Agent7ExecutionService
from app.agents.agent_08_risk_portfolio.approval import RiskTokenError
from app.agents.agent_08_risk_portfolio.risk import (
    BrokerContractSpec,
    RiskAccountState,
    RiskEvaluator,
    RiskPolicy,
)
from app.agents.agent_08_risk_portfolio.service import RiskPortfolioService
from app.core.safety import AccountSnapshot, DemoOnlyConfig
from app.data.models import Base, RiskApprovalToken, TradingEvent
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import AccountTradeMode, DecisionAction, TradeMode
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
NOW = AS_OF + timedelta(seconds=2)


def _proposal() -> TradeDecision:
    return TradeDecision(
        message_id="agent7-proposal-001",
        correlation_id="agent7-cycle-001",
        created_at_utc=NOW,
        data_as_of_utc=AS_OF,
        instrument="EURUSD",
        model_version="test-model",
        strategy_version="atr-levels-v1",
        action=DecisionAction.BUY,
        thesis="M5 and M15 agree.",
        entry_price=Decimal("1.1002"),
        stop_loss=Decimal("1.0987"),
        take_profit=Decimal("1.1032"),
        expires_at_utc=NOW + timedelta(seconds=60),
    )


def _account() -> AccountSnapshot:
    return AccountSnapshot(True, 123456, "Broker-Demo", AccountTradeMode.DEMO, True)


def _config() -> DemoOnlyConfig:
    return DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=False,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )


def _risk_inputs() -> tuple[RiskAccountState, BrokerContractSpec, MarketQuote]:
    account = RiskAccountState(
        account=_account(),
        equity=Decimal("10000"),
        free_margin=Decimal("5000"),
        daily_loss=Decimal("0"),
        peak_equity=Decimal("10000"),
        open_risk=Decimal("20"),
        open_positions=1,
        account_currency="USD",
        open_risk_by_instrument=(("EURUSD", Decimal("20")),),
    )
    contract = BrokerContractSpec(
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
    quote = MarketQuote(
        instrument="EURUSD",
        bid=Decimal("1.1000"),
        ask=Decimal("1.1002"),
        observed_at_utc=NOW,
        source="MT5-demo",
    )
    return account, contract, quote


class FakeExecutionClient:
    def __init__(self, *, failure: str | None = None, account: AccountSnapshot | None = None):
        self.failure = failure
        self.account = account or _account()
        self.calls = 0

    def account_snapshot(self) -> AccountSnapshot:
        return self.account

    def submit_market_order(
        self, proposal, *, volume: Decimal, now_utc: datetime, idempotency_key: str
    ) -> Mt5ExecutionResult:
        self.calls += 1
        if self.failure == "unknown":
            raise Mt5ExecutionUnknown("ambiguous response")
        if self.failure == "rejected":
            raise Mt5OrderRejected("broker preflight rejected")
        return Mt5ExecutionResult(
            status="FILLED",
            retcode=10009,
            order_ticket=111,
            deal_ticket=222,
            position_ticket=333,
            volume_filled=volume,
            price_filled=Decimal("1.1002"),
            comment="filled",
            protection_verified=True,
        )


def _session_factory():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)


def _issue_token(session_factory, proposal: TradeDecision) -> str:
    account, contract, quote = _risk_inputs()
    evaluator = RiskEvaluator(policy=RiskPolicy(), demo_config=_config())
    risk_service = RiskPortfolioService(evaluator, _config())
    with session_factory.begin() as session:
        result = risk_service.evaluate_and_issue(
            session,
            proposal,
            account=account,
            contract=contract,
            quote=quote,
            now_utc=NOW,
        )
    assert result.approval_token is not None
    return result.approval_token


def test_agent_7_consumes_token_and_persists_submission_idempotently() -> None:
    engine, sessions = _session_factory()
    proposal = _proposal()
    token = _issue_token(sessions, proposal)
    client = FakeExecutionClient()
    executor = Agent7ExecutionService(sessions, client)

    first = executor.execute(proposal, token, _account(), now_utc=NOW)
    second = executor.execute(proposal, token, _account(), now_utc=NOW)

    with sessions() as session:
        event = session.scalars(select(TradingEvent)).one()
        token_row = session.scalars(select(RiskApprovalToken)).one()
        assert event.event_kind == "SUBMITTED"
        assert token_row.consumed_at_utc is not None
    assert first.status == "SUBMITTED"
    assert first.already_processed is False
    assert second.already_processed is True
    assert client.calls == 1
    engine.dispose()


def test_agent_7_never_retries_ambiguous_submission() -> None:
    engine, sessions = _session_factory()
    proposal = _proposal()
    token = _issue_token(sessions, proposal)
    client = FakeExecutionClient(failure="unknown")
    executor = Agent7ExecutionService(sessions, client)

    first = executor.execute(proposal, token, _account(), now_utc=NOW)
    second = executor.execute(proposal, token, _account(), now_utc=NOW)

    with sessions() as session:
        event = session.scalars(select(TradingEvent)).one()
        assert event.event_kind == "UNKNOWN"
    assert first.status == "UNKNOWN"
    assert second.already_processed is True
    assert client.calls == 1
    engine.dispose()


def test_agent_7_rejects_account_switch_before_consuming_token() -> None:
    engine, sessions = _session_factory()
    proposal = _proposal()
    token = _issue_token(sessions, proposal)
    wrong = AccountSnapshot(True, 999999, "Broker-Demo", AccountTradeMode.DEMO, True)
    client = FakeExecutionClient(account=wrong)
    executor = Agent7ExecutionService(sessions, client)

    with pytest.raises(Mt5OrderRejected, match="differs"):
        executor.execute(proposal, token, _account(), now_utc=NOW)

    with sessions() as session:
        token_row = session.scalars(select(RiskApprovalToken)).one()
        assert token_row.consumed_at_utc is None
        assert len(session.scalars(select(TradingEvent)).all()) == 0
    assert client.calls == 0
    engine.dispose()


def test_agent_7_rejects_invalid_token_without_order_submission() -> None:
    engine, sessions = _session_factory()
    client = FakeExecutionClient()
    executor = Agent7ExecutionService(sessions, client)

    with pytest.raises(RiskTokenError):
        executor.execute(_proposal(), "not-a-token", _account(), now_utc=NOW)

    assert client.calls == 0
    engine.dispose()
