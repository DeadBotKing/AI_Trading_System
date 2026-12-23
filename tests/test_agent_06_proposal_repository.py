"""Tests for immutable, idempotent Agent 6 proposal persistence."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_06_decision.repository import TradeProposalRepository
from app.data.models import Base, TradeProposalRecord
from app.domain.contracts import TradeDecision
from app.domain.enums import DecisionAction
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def _proposal(message_id: str = "proposal-001") -> TradeDecision:
    return TradeDecision(
        message_id=message_id,
        correlation_id="cycle-001",
        created_at_utc=NOW,
        data_as_of_utc=NOW - timedelta(seconds=1),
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


def test_agent_6_proposal_repository_is_idempotent_for_exact_payload() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    repository = TradeProposalRepository()
    proposal = _proposal()

    with Session(engine) as session:
        first = repository.persist(session, proposal)
        session.commit()
        second = repository.persist(session, proposal)
        session.commit()

        assert first.proposal_sha256 == second.proposal_sha256
        assert first.record_id == second.record_id
        assert first.reused_existing is False
        assert second.reused_existing is True
        assert len(session.scalars(select(TradeProposalRecord)).all()) == 1
    engine.dispose()


def test_agent_6_proposal_repository_hashes_different_message_identity() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    repository = TradeProposalRepository()

    with Session(engine) as session:
        first = repository.persist(session, _proposal("proposal-001"))
        second = repository.persist(session, _proposal("proposal-002"))
        session.commit()

        assert first.proposal_sha256 != second.proposal_sha256
        assert len(session.scalars(select(TradeProposalRecord)).all()) == 2
    engine.dispose()


def test_agent_6_proposal_repository_rejects_hash_payload_conflict() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    repository = TradeProposalRepository()
    proposal = _proposal()

    with Session(engine) as session:
        persisted = repository.persist(session, proposal)
        session.commit()
        row = session.get(TradeProposalRecord, persisted.record_id)
        assert row is not None
        row.payload = {**row.payload, "thesis": "tampered payload"}
        session.commit()

        with pytest.raises(ValueError, match="different payload"):
            repository.persist(session, proposal)
    engine.dispose()
