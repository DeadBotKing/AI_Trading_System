"""Orchestrate Agent 8 evaluation, audit persistence and approval issuance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.agent_06_decision.repository import TradeProposalRepository
from app.agents.agent_08_risk_portfolio.approval import RiskApprovalTokenService
from app.agents.agent_08_risk_portfolio.risk import (
    BrokerContractSpec,
    RiskAccountState,
    RiskAssessment,
    RiskEvaluator,
)
from app.core.safety import DemoOnlyConfig
from app.data.models import AuditEvent, RiskDecisionRecord
from app.domain.contracts import MarketQuote, TradeDecision


@dataclass(frozen=True, slots=True)
class RiskPortfolioResult:
    proposal_sha256: str
    assessment: RiskAssessment
    approval_token: str | None


class RiskPortfolioService:
    """Persist every risk decision; issue a one-time token only after approval."""

    def __init__(
        self,
        evaluator: RiskEvaluator,
        demo_config: DemoOnlyConfig,
        *,
        proposal_repository: TradeProposalRepository | None = None,
        token_service: RiskApprovalTokenService | None = None,
        approval_ttl_seconds: int = 30,
    ) -> None:
        if approval_ttl_seconds <= 0:
            raise ValueError("approval_ttl_seconds must be positive")
        self._evaluator = evaluator
        self._demo_config = demo_config
        self._proposals = proposal_repository or TradeProposalRepository()
        self._tokens = token_service or RiskApprovalTokenService()
        self._approval_ttl_seconds = approval_ttl_seconds

    def evaluate_and_issue(
        self,
        session: Session,
        proposal: TradeDecision,
        *,
        account: RiskAccountState,
        contract: BrokerContractSpec,
        quote: MarketQuote,
        now_utc: datetime,
    ) -> RiskPortfolioResult:
        persisted = self._proposals.persist(session, proposal)
        assessment = self._evaluator.evaluate(
            proposal,
            account=account,
            contract=contract,
            quote=quote,
            now_utc=now_utc,
        )
        payload: dict[str, Any] = {
            "assessment": {
                "approved": assessment.approved,
                "reason_codes": list(assessment.reason_codes),
                "volume": str(assessment.volume) if assessment.volume is not None else None,
                "risk_amount": (
                    str(assessment.risk_amount) if assessment.risk_amount is not None else None
                ),
                "reward_risk_ratio": (
                    str(assessment.reward_risk_ratio)
                    if assessment.reward_risk_ratio is not None
                    else None
                ),
                "required_margin": (
                    str(assessment.required_margin)
                    if assessment.required_margin is not None
                    else None
                ),
                "risk_budget": (
                    str(assessment.risk_budget) if assessment.risk_budget is not None else None
                ),
            },
            "account": {
                "login": account.account.login,
                "server": account.account.server,
                "trade_mode": account.account.trade_mode.value,
                "equity": str(account.equity),
                "free_margin": str(account.free_margin),
                "daily_loss": str(account.daily_loss),
                "peak_equity": str(account.peak_equity),
                "open_risk": str(account.open_risk),
                "open_risk_by_instrument": {
                    instrument: str(risk) for instrument, risk in account.open_risk_by_instrument
                },
                "open_positions": account.open_positions,
                "pending_orders": account.pending_orders,
                "account_currency": account.account_currency,
                "unprotected_positions": account.unprotected_positions,
            },
            "contract": {
                "instrument": contract.instrument,
                "tick_size": str(contract.tick_size),
                "tick_value_per_lot": str(contract.tick_value_per_lot),
                "tick_value_currency": contract.tick_value_currency,
                "conversion_rate_to_account": str(contract.conversion_rate_to_account),
                "volume_min": str(contract.volume_min),
                "volume_max": str(contract.volume_max),
                "volume_step": str(contract.volume_step),
                "margin_per_lot": str(contract.margin_per_lot),
                "observed_at_utc": contract.observed_at_utc.isoformat(),
            },
            "quote": {
                "bid": str(quote.bid),
                "ask": str(quote.ask),
                "observed_at_utc": quote.observed_at_utc.isoformat(),
                "source": quote.source,
            },
        }
        session.add(
            RiskDecisionRecord(
                proposal_sha256=persisted.proposal_sha256,
                approved=assessment.approved,
                reason_codes=list(assessment.reason_codes),
                created_at_utc=now_utc,
                payload=payload,
            )
        )
        session.add(
            AuditEvent(
                actor="agent_08_risk_portfolio",
                event_type="RISK_DECISION_RECORDED",
                correlation_id=proposal.correlation_id,
                occurred_at_utc=now_utc,
                payload={
                    "proposal_sha256": persisted.proposal_sha256,
                    "approved": assessment.approved,
                    "reason_codes": list(assessment.reason_codes),
                },
            )
        )
        session.flush()

        token: str | None = None
        if assessment.approved:
            token = self._tokens.issue(
                session,
                proposal,
                assessment,
                account.account,
                now_utc=now_utc,
                demo_config=self._demo_config,
                ttl_seconds=self._approval_ttl_seconds,
            )
        return RiskPortfolioResult(persisted.proposal_sha256, assessment, token)
