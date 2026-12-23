"""Single-use, proposal-bound risk approval tokens for Agent 7."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.safety import AccountSnapshot, DemoOnlyConfig, DemoOnlyGuard, SafetyViolation
from app.data.models import (
    AuditEvent,
    RiskApprovalToken,
    RiskDecisionRecord,
    TradeProposalRecord,
)
from app.domain.contracts import TradeDecision
from app.agents.agent_08_risk_portfolio.risk import RiskAssessment, proposal_sha256


class RiskTokenError(RuntimeError):
    """A risk approval token is invalid, expired, mismatched or already consumed."""


@dataclass(frozen=True, slots=True)
class ConsumedRiskApproval:
    proposal_sha256: str
    instrument: str
    side: str
    volume: str
    account_login: str
    account_server: str
    consumed_at_utc: datetime


def _database_datetime_utc(value: datetime) -> datetime:
    """Normalize SQLite's timezone-naive round-trip to the UTC contract."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class RiskApprovalTokenService:
    """Issue and atomically consume opaque one-time approvals; caller owns transaction."""

    def issue(
        self,
        session: Session,
        proposal: TradeDecision,
        assessment: RiskAssessment,
        account: AccountSnapshot,
        *,
        now_utc: datetime,
        demo_config: DemoOnlyConfig,
        ttl_seconds: int = 30,
    ) -> str:
        self._validate_now(now_utc)
        digest = proposal_sha256(proposal)
        if not assessment.approved or assessment.volume is None:
            raise RiskTokenError("risk assessment is not approved")
        if assessment.proposal_sha256 != digest:
            raise RiskTokenError("risk assessment does not match the proposal")
        try:
            DemoOnlyGuard.validate(demo_config, account)
        except SafetyViolation as exc:
            raise RiskTokenError("risk token can only be issued for the configured demo account") from exc
        if proposal.expires_at_utc is None or proposal.expires_at_utc <= now_utc:
            raise RiskTokenError("proposal is expired")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")

        stored_proposal = session.scalar(
            select(TradeProposalRecord)
            .where(TradeProposalRecord.proposal_sha256 == digest)
            .with_for_update()
        )
        if stored_proposal is None:
            raise RiskTokenError("proposal must be persisted before risk approval")
        if stored_proposal.payload != proposal.model_dump(mode="json"):
            raise RiskTokenError("persisted proposal payload does not match the supplied proposal")

        active = session.scalar(
            select(RiskApprovalToken).where(
                RiskApprovalToken.proposal_sha256 == digest,
                RiskApprovalToken.consumed_at_utc.is_(None),
                RiskApprovalToken.expires_at_utc > now_utc,
            )
        )
        if active is not None:
            raise RiskTokenError("an active risk approval token already exists for this proposal")

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = min(
            proposal.expires_at_utc,
            now_utc + timedelta(seconds=ttl_seconds),
        )
        session.add(
            RiskDecisionRecord(
                proposal_sha256=digest,
                approved=True,
                reason_codes=[],
                created_at_utc=now_utc,
                payload={
                    "volume": str(assessment.volume),
                    "risk_amount": str(assessment.risk_amount),
                    "reward_risk_ratio": str(assessment.reward_risk_ratio),
                    "required_margin": str(assessment.required_margin),
                    "risk_budget": str(assessment.risk_budget),
                    "account_login": str(account.login),
                    "account_server": account.server,
                },
            )
        )
        session.add(
            RiskApprovalToken(
                token_hash=token_hash,
                proposal_sha256=digest,
                account_login=str(account.login),
                account_server=account.server,
                instrument=proposal.instrument or "",
                side=proposal.action.value,
                volume=assessment.volume,
                created_at_utc=now_utc,
                expires_at_utc=expires_at,
            )
        )
        session.add(
            AuditEvent(
                actor="agent_08_risk_portfolio",
                event_type="RISK_APPROVAL_TOKEN_ISSUED",
                correlation_id=proposal.correlation_id,
                occurred_at_utc=now_utc,
                payload={
                    "proposal_sha256": digest,
                    "token_hash": token_hash,
                    "expires_at_utc": expires_at.isoformat(),
                },
            )
        )
        session.flush()
        return raw_token

    def consume(
        self,
        session: Session,
        raw_token: str,
        proposal: TradeDecision,
        account: AccountSnapshot,
        *,
        now_utc: datetime,
    ) -> ConsumedRiskApproval:
        self._validate_now(now_utc)
        if not raw_token.strip():
            raise RiskTokenError("token is empty")
        if (
            not account.connected
            or account.trade_mode.value != "demo"
            or account.login is None
            or account.server is None
        ):
            raise RiskTokenError("execution account is not a connected demo account")
        digest = proposal_sha256(proposal)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        token = session.scalar(
            select(RiskApprovalToken)
            .where(RiskApprovalToken.token_hash == token_hash)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if token is None:
            raise RiskTokenError("risk approval token was not found")
        if token.consumed_at_utc is not None:
            raise RiskTokenError("risk approval token has already been consumed")
        if _database_datetime_utc(token.expires_at_utc) <= now_utc:
            raise RiskTokenError("risk approval token has expired")
        if token.proposal_sha256 != digest:
            raise RiskTokenError("risk approval token is bound to another proposal")
        if token.account_login != str(account.login) or token.account_server != account.server:
            raise RiskTokenError("risk approval token is bound to another demo account")

        result = session.execute(
            update(RiskApprovalToken)
            .where(
                RiskApprovalToken.id == token.id,
                RiskApprovalToken.consumed_at_utc.is_(None),
                RiskApprovalToken.expires_at_utc > now_utc,
            )
            .values(consumed_at_utc=now_utc)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise RiskTokenError("risk approval token was consumed concurrently or expired")
        session.add(
            AuditEvent(
                actor="agent_07_execution",
                event_type="RISK_APPROVAL_TOKEN_CONSUMED",
                correlation_id=proposal.correlation_id,
                occurred_at_utc=now_utc,
                payload={
                    "proposal_sha256": digest,
                    "token_hash": token_hash,
                    "instrument": token.instrument,
                    "volume": str(token.volume),
                },
            )
        )
        session.flush()
        return ConsumedRiskApproval(
            proposal_sha256=digest,
            instrument=token.instrument,
            side=token.side,
            volume=str(token.volume),
            account_login=token.account_login,
            account_server=token.account_server,
            consumed_at_utc=now_utc,
        )

    @staticmethod
    def _validate_now(now_utc: datetime) -> None:
        if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
            raise ValueError("now_utc must be UTC-aware")
