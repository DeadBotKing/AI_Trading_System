"""Idempotent persistence for immutable Agent 6 trade proposals."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data.models import TradeProposalRecord
from app.domain.contracts import TradeDecision
from app.domain.hashing import model_payload_sha256


@dataclass(frozen=True, slots=True)
class PersistedTradeProposal:
    record_id: int
    proposal_sha256: str
    reused_existing: bool


class TradeProposalRepository:
    """Persist each exact proposal payload once; caller owns the transaction."""

    def persist(self, session: Session, proposal: TradeDecision) -> PersistedTradeProposal:
        digest = model_payload_sha256(proposal)
        payload = proposal.model_dump(mode="json")
        existing = session.scalar(
            select(TradeProposalRecord)
            .where(TradeProposalRecord.proposal_sha256 == digest)
            .with_for_update()
        )
        if existing is not None:
            if existing.payload != payload:
                raise ValueError("stored proposal hash resolves to a different payload")
            return PersistedTradeProposal(existing.id, digest, True)

        record = TradeProposalRecord(
            correlation_id=proposal.correlation_id,
            proposal_sha256=digest,
            instrument=proposal.instrument or "",
            decision=proposal.action.value,
            payload=payload,
            created_at_utc=proposal.created_at_utc,
        )
        session.add(record)
        session.flush()
        return PersistedTradeProposal(record.id, digest, False)
