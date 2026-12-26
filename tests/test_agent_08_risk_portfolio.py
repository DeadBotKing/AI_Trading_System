"""Unit and persistence tests for Agent 8 deterministic risk and approval tokens."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_08_risk_portfolio.approval import (
    RiskApprovalTokenService,
    RiskTokenError,
)
from app.agents.agent_08_risk_portfolio.risk import (
    BrokerContractSpec,
    RiskAccountState,
    RiskAssessment,
    RiskEvaluator,
    RiskPolicy,
    proposal_sha256,
)
from app.agents.agent_08_risk_portfolio.service import RiskPortfolioService
from app.core.safety import AccountSnapshot, DemoOnlyConfig
from app.data.models import (
    AuditEvent,
    Base,
    RiskApprovalToken,
    RiskDecisionRecord,
    TradeProposalRecord,
)
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import AccountTradeMode, DecisionAction, TradeMode
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
NOW = AS_OF + timedelta(seconds=2)


def _proposal(
    *,
    action: DecisionAction = DecisionAction.BUY,
    entry: Decimal = Decimal("1.1002"),
    stop: Decimal = Decimal("1.0987"),
    target: Decimal = Decimal("1.1032"),
) -> TradeDecision:
    return TradeDecision(
        message_id="proposal-001",
        correlation_id="cycle-001",
        created_at_utc=NOW,
        data_as_of_utc=AS_OF,
        instrument="EURUSD",
        model_version="test-model",
        strategy_version="atr-levels-v1",
        action=action,
        thesis="M5 and M15 agree.",
        entry_price=entry,
        stop_loss=stop,
        take_profit=target,
        expires_at_utc=NOW + timedelta(seconds=60),
    )


def _account(
    *,
    mode: AccountTradeMode = AccountTradeMode.DEMO,
    login: int = 123456,
    equity: Decimal = Decimal("10000"),
    free_margin: Decimal = Decimal("5000"),
    daily_loss: Decimal = Decimal("0"),
    peak_equity: Decimal = Decimal("10000"),
    open_risk: Decimal = Decimal("20"),
    open_positions: int = 1,
    open_risk_by_instrument: tuple[tuple[str, Decimal], ...] | None = None,
    pending_orders: int = 0,
) -> RiskAccountState:
    return RiskAccountState(
        account=AccountSnapshot(
            connected=True,
            login=login,
            server="Broker-Demo",
            trade_mode=mode,
            trade_allowed=True,
        ),
        equity=equity,
        free_margin=free_margin,
        daily_loss=daily_loss,
        peak_equity=peak_equity,
        open_risk=open_risk,
        open_positions=open_positions,
        account_currency="USD",
        pending_orders=pending_orders,
        open_risk_by_instrument=(
            open_risk_by_instrument
            if open_risk_by_instrument is not None
            else (("EURUSD", open_risk),)
            if open_positions > 0 and open_risk > 0
            else ()
        ),
    )


def _demo_config() -> DemoOnlyConfig:
    return DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=False,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )


def _contract(
    *,
    observed_at: datetime = NOW,
    tick_size: Decimal = Decimal("0.0001"),
    tick_value: Decimal = Decimal("10"),
    volume_min: Decimal = Decimal("0.01"),
    volume_max: Decimal = Decimal("100"),
    volume_step: Decimal = Decimal("0.01"),
    margin_per_lot: Decimal = Decimal("1000"),
) -> BrokerContractSpec:
    return BrokerContractSpec(
        instrument="EURUSD",
        tick_size=tick_size,
        tick_value_per_lot=tick_value,
        tick_value_currency="USD",
        conversion_rate_to_account=Decimal("1"),
        volume_min=volume_min,
        volume_max=volume_max,
        volume_step=volume_step,
        margin_per_lot=margin_per_lot,
        commission_per_lot_round_turn=Decimal("7"),
        slippage_cost_per_lot=Decimal("3"),
        point=Decimal("0.00001"),
        stops_level_points=10,
        observed_at_utc=observed_at,
    )


def _quote(
    *,
    bid: Decimal = Decimal("1.1000"),
    ask: Decimal = Decimal("1.1002"),
    observed_at: datetime = NOW,
) -> MarketQuote:
    return MarketQuote(
        instrument="EURUSD",
        bid=bid,
        ask=ask,
        observed_at_utc=observed_at,
        source="MT5-demo",
    )


def _evaluator(policy: RiskPolicy | None = None) -> RiskEvaluator:
    return RiskEvaluator(policy=policy or RiskPolicy(), demo_config=_demo_config())


def test_agent_8_approves_sized_demo_trade_with_cost_adjusted_reward_risk() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )

    assert result.approved is True
    assert result.volume == Decimal("0.15")
    assert result.risk_amount == Decimal("24.00")
    assert result.reward_risk_ratio == Decimal("1.8125")
    assert result.required_margin == Decimal("150.00")
    assert result.reason_codes == ()
    assert len(result.proposal_sha256) == 64


@pytest.mark.parametrize(
    ("account", "config", "reason"),
    [
        (_account(mode=AccountTradeMode.REAL), _demo_config(), "demo_safety"),
        (_account(login=999999), _demo_config(), "demo_safety"),
        (
            _account(),
            DemoOnlyConfig(
                trading_mode=TradeMode.DEMO,
                live_trading_enabled=False,
                kill_switch_active=True,
                expected_demo_login=123456,
                expected_demo_server="Broker-Demo",
            ),
            "demo_safety",
        ),
    ],
)
def test_agent_8_fails_closed_on_demo_account_safety(
    account: RiskAccountState, config: DemoOnlyConfig, reason: str
) -> None:
    result = RiskEvaluator(policy=RiskPolicy(), demo_config=config).evaluate(
        _proposal(),
        account=account,
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert result.approved is False
    assert any(item.startswith(reason) for item in result.reason_codes)


@pytest.mark.parametrize(
    ("account", "reason"),
    [
        (_account(daily_loss=Decimal("150")), "daily_loss_limit_reached"),
        (_account(daily_loss=Decimal("200")), "daily_loss_limit_reached"),
        (
            _account(peak_equity=Decimal("11000"), equity=Decimal("10000")),
            "maximum_drawdown_reached",
        ),
        (_account(open_positions=5), "maximum_open_positions_reached"),
        (_account(open_risk=Decimal("100")), "portfolio_open_risk_limit_reached"),
    ],
)
def test_agent_8_enforces_portfolio_limits(account: RiskAccountState, reason: str) -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=account,
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert result.approved is False
    assert reason in result.reason_codes


@pytest.mark.parametrize(
    ("contract", "quote", "reason"),
    [
        (_contract(observed_at=NOW - timedelta(days=2)), _quote(), "contract_metadata_stale"),
        (_contract(), _quote(observed_at=NOW - timedelta(seconds=10)), "quote_stale"),
        (_contract(), _quote(ask=Decimal("1.1010")), "spread_limit_exceeded"),
        (_contract(tick_size=Decimal("0.0005")), _quote(), "proposal_price_not_tick_aligned"),
    ],
)
def test_agent_8_rejects_stale_or_invalid_market_metadata(
    contract: BrokerContractSpec, quote: MarketQuote, reason: str
) -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(),
        contract=contract,
        quote=quote,
        now_utc=NOW,
    )
    assert result.approved is False
    assert reason in result.reason_codes


def test_agent_8_rejects_entry_price_that_moved_after_proposal() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(),
        contract=_contract(),
        quote=_quote(ask=Decimal("1.1005")),
        now_utc=NOW,
    )
    assert result.approved is False
    assert "proposal_entry_price_moved" in result.reason_codes


def test_agent_8_rejects_reward_risk_below_policy() -> None:
    result = _evaluator().evaluate(
        _proposal(target=Decimal("1.1010")),
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert result.approved is False
    assert result.reason_codes == ("minimum_reward_risk_not_met",)


def test_agent_8_rejects_non_directional_proposal() -> None:
    proposal = TradeDecision(
        message_id="no-trade-001",
        correlation_id="cycle-001",
        created_at_utc=NOW,
        data_as_of_utc=AS_OF,
        instrument="EURUSD",
        model_version="test-model",
        strategy_version="atr-levels-v1",
        action=DecisionAction.NO_TRADE,
        thesis="No directional agreement.",
    )
    result = _evaluator().evaluate(
        proposal,
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert result.approved is False
    assert "non_directional_proposal" in result.reason_codes


def test_agent_8_respects_volume_minimum_and_margin_capacity() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(free_margin=Decimal("5")),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert result.approved is False
    assert "minimum_volume_exceeds_risk_or_margin_budget" in result.reason_codes


def test_agent_8_token_is_bound_to_proposal_account_and_consumed_once() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    account = _account().account
    assessment = _evaluator().evaluate(
        proposal,
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    assert assessment.approved
    digest = proposal_sha256(proposal)
    service = RiskApprovalTokenService()

    with Session(engine) as session:
        session.add(
            TradeProposalRecord(
                correlation_id=proposal.correlation_id,
                proposal_sha256=assessment.proposal_sha256,
                instrument=proposal.instrument or "",
                decision=proposal.action.value,
                payload=proposal.model_dump(mode="json"),
                created_at_utc=NOW,
            )
        )
        session.commit()
        session.add(
            RiskDecisionRecord(
                proposal_sha256=assessment.proposal_sha256,
                approved=True,
                reason_codes=[],
                created_at_utc=NOW,
                payload={"approved": True},
            )
        )
        session.flush()
        raw = service.issue(
            session,
            proposal,
            assessment,
            account,
            now_utc=NOW,
            demo_config=_demo_config(),
        )
        session.commit()
        token_record = session.scalars(select(RiskApprovalToken)).one()
        assert token_record.token_hash != raw
        assert len(token_record.token_hash) == 64
        assert len(session.scalars(select(RiskDecisionRecord)).all()) == 1

        consumed = service.consume(session, raw, proposal, account, now_utc=NOW)
        session.commit()
        assert consumed.proposal_sha256 == digest
        assert consumed.instrument == "EURUSD"
        assert len(session.scalars(select(AuditEvent)).all()) == 2
        with pytest.raises(RiskTokenError, match="already been consumed"):
            service.consume(session, raw, proposal, account, now_utc=NOW)
    engine.dispose()


def test_agent_8_token_rejects_account_mismatch_and_expiry() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    assessment = _evaluator().evaluate(
        proposal,
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    service = RiskApprovalTokenService()
    with Session(engine) as session:
        session.add(
            TradeProposalRecord(
                correlation_id=proposal.correlation_id,
                proposal_sha256=assessment.proposal_sha256,
                instrument=proposal.instrument or "",
                decision=proposal.action.value,
                payload=proposal.model_dump(mode="json"),
                created_at_utc=NOW,
            )
        )
        session.commit()
        session.add(
            RiskDecisionRecord(
                proposal_sha256=assessment.proposal_sha256,
                approved=True,
                reason_codes=[],
                created_at_utc=NOW,
                payload={"approved": True},
            )
        )
        session.flush()
        raw = service.issue(
            session,
            proposal,
            assessment,
            _account().account,
            now_utc=NOW,
            demo_config=_demo_config(),
        )
        session.commit()
        wrong_account = AccountSnapshot(True, 999999, "Broker-Demo", AccountTradeMode.DEMO, True)
        with pytest.raises(RiskTokenError, match="another demo account"):
            service.consume(session, raw, proposal, wrong_account, now_utc=NOW)
        with pytest.raises(RiskTokenError, match="expired"):
            service.consume(
                session,
                raw,
                proposal,
                _account().account,
                now_utc=NOW + timedelta(seconds=31),
            )
    engine.dispose()


def test_agent_8_cannot_issue_token_for_unapproved_risk() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    rejected = RiskAssessment(
        approved=False,
        proposal_sha256=proposal_sha256(proposal),
        reason_codes=("daily_loss_limit_reached",),
        volume=None,
        risk_amount=None,
        reward_risk_ratio=None,
        required_margin=None,
        risk_budget=None,
    )
    with Session(engine) as session:
        with pytest.raises(RiskTokenError, match="not approved"):
            RiskApprovalTokenService().issue(
                session,
                proposal,
                rejected,
                _account().account,
                now_utc=NOW,
                demo_config=_demo_config(),
            )
    engine.dispose()


def test_agent_8_refuses_to_issue_token_for_real_account_even_with_approved_assessment() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    assessment = _evaluator().evaluate(
        proposal,
        account=_account(),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )
    with Session(engine) as session:
        session.add(
            TradeProposalRecord(
                correlation_id=proposal.correlation_id,
                proposal_sha256=assessment.proposal_sha256,
                instrument=proposal.instrument or "",
                decision=proposal.action.value,
                payload=proposal.model_dump(mode="json"),
                created_at_utc=NOW,
            )
        )
        session.commit()
        real_account = AccountSnapshot(True, 123456, "Broker-Demo", AccountTradeMode.REAL, True)
        with pytest.raises(RiskTokenError, match="configured demo account"):
            RiskApprovalTokenService().issue(
                session,
                proposal,
                assessment,
                real_account,
                now_utc=NOW,
                demo_config=_demo_config(),
            )
    engine.dispose()


def test_agent_8_persists_rejected_risk_decisions_without_issuing_tokens() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    service = RiskPortfolioService(_evaluator(), _demo_config())
    with Session(engine) as session:
        result = service.evaluate_and_issue(
            session,
            proposal,
            account=_account(daily_loss=Decimal("250")),
            contract=_contract(),
            quote=_quote(),
            now_utc=NOW,
        )
        session.commit()
        assert result.assessment.approved is False
        assert result.approval_token is None
        record = session.scalars(select(RiskDecisionRecord)).one()
        assert record.approved is False
        assert "daily_loss_limit_reached" in record.reason_codes
        assert len(session.scalars(select(TradeProposalRecord)).all()) == 1
        assert len(session.scalars(select(RiskApprovalToken)).all()) == 0
    engine.dispose()


def test_agent_8_orchestrator_persists_approval_before_issuing_token() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    proposal = _proposal()
    service = RiskPortfolioService(_evaluator(), _demo_config())
    with Session(engine) as session:
        result = service.evaluate_and_issue(
            session,
            proposal,
            account=_account(),
            contract=_contract(),
            quote=_quote(),
            now_utc=NOW,
        )
        session.commit()
        assert result.assessment.approved is True
        assert result.approval_token is not None
        decisions = session.scalars(select(RiskDecisionRecord)).all()
        assert len(decisions) == 1 and decisions[0].approved is True
        assert len(session.scalars(select(RiskApprovalToken)).all()) == 1
    engine.dispose()


def test_agent_8_enforces_per_instrument_open_risk_concentration() -> None:
    account = _account(
        open_risk=Decimal("50"),
        open_risk_by_instrument=(("EURUSD", Decimal("50")),),
    )
    result = _evaluator().evaluate(
        _proposal(),
        account=account,
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )

    assert result.approved is False
    assert result.reason_codes == ("instrument_open_risk_limit_reached",)


def test_agent_8_rejects_missing_instrument_risk_breakdown() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(open_risk_by_instrument=()),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )

    assert result.approved is False
    assert "instrument_risk_snapshot_missing" in result.reason_codes


def test_agent_8_rejects_invalid_instrument_risk_values_without_crashing() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(open_risk_by_instrument=(("EURUSD", Decimal("-1")),)),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )

    assert result.approved is False
    assert "invalid_portfolio_snapshot" in result.reason_codes



def test_agent_8_rejects_new_entries_while_pending_orders_exist() -> None:
    result = _evaluator().evaluate(
        _proposal(),
        account=_account(pending_orders=1),
        contract=_contract(),
        quote=_quote(),
        now_utc=NOW,
    )

    assert result.approved is False
    assert "pending_orders_present" in result.reason_codes
