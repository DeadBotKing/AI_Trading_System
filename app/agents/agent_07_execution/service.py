"""Agent 7 execution workflow with one-shot idempotency and token consumption."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.mt5.execution import (
    Mt5ExecutionClient,
    Mt5ExecutionError,
    Mt5ExecutionUnknown,
    Mt5OrderRejected,
)
from app.agents.agent_08_risk_portfolio.approval import RiskApprovalTokenService
from app.agents.agent_08_risk_portfolio.risk import proposal_sha256
from app.core.safety import AccountSnapshot
from app.data.models import TradingEvent
from app.domain.contracts import TradeDecision


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    status: str
    idempotency_key: str
    broker_ticket: str | None
    detail: str
    already_processed: bool


class Agent7ExecutionService:
    """Consume one approval, persist SUBMITTING, send once and persist the outcome."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        mt5: Mt5ExecutionClient,
        *,
        token_service: RiskApprovalTokenService | None = None,
    ) -> None:
        self._sessions = session_factory
        self._mt5 = mt5
        self._tokens = token_service or RiskApprovalTokenService()

    def execute(
        self,
        proposal: TradeDecision,
        raw_approval_token: str,
        expected_account: AccountSnapshot,
        *,
        now_utc: datetime,
    ) -> ExecutionOutcome:
        if now_utc.tzinfo is None or now_utc.utcoffset() != UTC.utcoffset(now_utc):
            raise ValueError("now_utc must be UTC-aware")
        proposal_hash = proposal_sha256(proposal)
        idempotency_key = hashlib.sha256(
            f"{proposal_hash}:mt5-market-order-v1".encode()
        ).hexdigest()
        verified_account = self._mt5.account_snapshot()
        if verified_account != expected_account:
            raise Mt5OrderRejected("connected MT5 account differs from expected account")

        with self._sessions.begin() as session:
            existing = session.scalar(
                select(TradingEvent)
                .where(TradingEvent.idempotency_key == idempotency_key)
                .with_for_update()
            )
            if existing is not None:
                return ExecutionOutcome(
                    status=existing.event_kind,
                    idempotency_key=idempotency_key,
                    broker_ticket=existing.broker_ticket,
                    detail=str(existing.payload.get("detail", "submission already recorded")),
                    already_processed=True,
                )
            approval = self._tokens.consume(
                session,
                raw_approval_token,
                proposal,
                verified_account,
                now_utc=now_utc,
            )
            event = TradingEvent(
                event_kind="SUBMITTING",
                idempotency_key=idempotency_key,
                broker_ticket=None,
                correlation_id=proposal.correlation_id,
                occurred_at_utc=now_utc,
                payload={
                    "proposal_sha256": proposal_hash,
                    "account_login": approval.account_login,
                    "account_server": approval.account_server,
                    "instrument": approval.instrument,
                    "side": approval.side,
                    "approved_volume": approval.volume,
                    "detail": "approval consumed; one MT5 submission attempt follows",
                },
            )
            session.add(event)
            session.flush()

        try:
            result = self._mt5.submit_market_order(
                proposal,
                volume=Decimal(approval.volume),
                now_utc=now_utc,
                idempotency_key=idempotency_key,
            )
        except Mt5ExecutionUnknown as exc:
            final_status = "UNKNOWN"
            ticket = None
            payload: dict[str, Any] = {"detail": str(exc), "proposal_sha256": proposal_hash}
        except (Mt5OrderRejected, Mt5ExecutionError) as exc:
            final_status = "REJECTED"
            ticket = None
            payload = {"detail": str(exc), "proposal_sha256": proposal_hash}
        except Exception as exc:
            # Unexpected failures after SUBMITTING are treated as ambiguous; never retry.
            final_status = "UNKNOWN"
            ticket = None
            payload = {
                "detail": f"unexpected execution failure: {type(exc).__name__}",
                "proposal_sha256": proposal_hash,
            }
        else:
            if not result.protection_verified:
                final_status = "PROTECT_FAIL"
            elif result.status == "PARTIAL":
                final_status = "PARTIAL"
            elif result.status == "PLACED":
                final_status = "PLACED"
            else:
                final_status = "SUBMITTED"
            ticket = str(result.order_ticket) if result.order_ticket is not None else None
            payload = {
                "proposal_sha256": proposal_hash,
                "retcode": result.retcode,
                "order_ticket": result.order_ticket,
                "deal_ticket": result.deal_ticket,
                "position_ticket": result.position_ticket,
                "volume_filled": str(result.volume_filled),
                "price_filled": str(result.price_filled),
                "protection_verified": result.protection_verified,
                "broker_comment": result.comment,
                "detail": (
                    "broker accepted order; protective SL/TP verified"
                    if result.protection_verified
                    else "broker response received but protective SL/TP could not be verified; halt"
                ),
            }

        with self._sessions.begin() as session:
            final_event = session.scalar(
                select(TradingEvent)
                .where(TradingEvent.idempotency_key == idempotency_key)
                .with_for_update()
            )
            if final_event is None:
                raise RuntimeError("SUBMITTING event disappeared during broker submission")
            final_event.event_kind = final_status
            final_event.broker_ticket = ticket
            final_event.occurred_at_utc = now_utc
            final_event.payload = payload
        return ExecutionOutcome(
            status=final_status,
            idempotency_key=idempotency_key,
            broker_ticket=ticket,
            detail=str(payload.get("detail", "")),
            already_processed=False,
        )
