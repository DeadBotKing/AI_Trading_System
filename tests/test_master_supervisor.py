"""Tests for the read-only Master Supervisor evidence service."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest
from app.agent_workspace.server import create_app
from app.agent_workspace.supervisor import MasterSupervisorService
from app.data.models import Base, Forecast, SupervisorRecord, TradeProposalRecord
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


class FakeProvider:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.last_text = ""

    def analyze(self, *, title: str, text: str, schema: Mapping[str, Any]) -> Mapping[str, Any]:
        assert title == "Master Supervisor evidence review"
        self.last_text = text
        assert schema["type"] == "object"
        return self.response


def _service(response: dict[str, Any]) -> tuple[MasterSupervisorService, FakeProvider]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    provider = FakeProvider(response)
    return (
        MasterSupervisorService(
            session_factory=factory,
            provider=provider,
            model_version="test-local-model",
        ),
        provider,
    )


def test_supervisor_uses_saved_evidence_and_returns_cited_advisory() -> None:
    service, provider = _service(
        {
            "summary": "The stored proposal is a NO_TRADE decision.",
            "observations": ["One proposal record is available."],
            "hypotheses": [],
            "evidence_record_ids": ["trade_proposal:1"],
            "missing_evidence": ["No realized outcome is stored."],
            "recommended_next_steps": ["Wait for a complete evaluation sample."],
            "uncertainty": "The evidence set is small.",
        }
    )
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    with service._session_factory() as session:
        session.add(
            TradeProposalRecord(
                id=1,
                correlation_id="cycle-1",
                proposal_sha256="a" * 64,
                instrument="EURUSD",
                decision="NO_TRADE",
                payload={"reason_codes": ["insufficient_data"], "secret": "must-not-leak"},
                created_at_utc=now,
            )
        )
        session.add(
            Forecast(
                id=2,
                instrument="EURUSD",
                horizon="M15",
                issued_at_utc=now,
                target_time_utc=now,
                model_version="forecast-v1",
                forecast_values={"direction": "NEUTRAL", "confidence": 0.4},
            )
        )
        session.commit()

    response = asyncio.run(service.respond("Review the latest decision", thread_id="thread-1"))
    sent_context = json.loads(provider.last_text)
    assert sent_context["evidence_record_count"] == 2
    assert sent_context["evidence_records"][0]["record_id"] == "trade_proposal:1"
    assert "secret" not in provider.last_text
    assert "NO_TRADE" in response
    assert "مجوز معامله" in response


def test_supervisor_rejects_model_citations_not_in_snapshot() -> None:
    service, _ = _service(
        {
            "summary": "Unsupported citation test.",
            "observations": [],
            "hypotheses": [],
            "evidence_record_ids": ["trade_proposal:999"],
            "missing_evidence": [],
            "recommended_next_steps": [],
            "uncertainty": "No evidence was available.",
        }
    )

    with pytest.raises(ValueError, match="outside the supplied snapshot"):
        service._analyze("Review", "thread-2", [])


def test_supervisor_requires_non_empty_model_version() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    factory = sessionmaker(bind=engine)
    with pytest.raises(ValueError, match="model_version"):
        MasterSupervisorService(
            session_factory=factory,
            provider=FakeProvider({}),
            model_version=" ",
        )


def test_workspace_rejects_remote_database_host() -> None:
    with pytest.raises(ValueError, match="loopback PostgreSQL"):
        create_app(
            {
                "DATABASE_URL": "postgresql+psycopg://user:pass@db.example.com:5432/trading",
                "LOCAL_LLM_BASE_URL": "http://127.0.0.1:8888/v1",
                "LOCAL_LLM_MODEL": "local-model",
            }
        )


def test_supervisor_persists_idempotent_append_only_review() -> None:
    service, _ = _service(
        {
            "summary": "Evidence review completed.",
            "observations": ["One stored proposal was reviewed."],
            "hypotheses": [],
            "evidence_record_ids": ["trade_proposal:11"],
            "missing_evidence": [],
            "recommended_next_steps": ["Collect realized outcomes."],
            "uncertainty": "Outcome data is not yet available.",
        }
    )
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    with service._session_factory() as session:
        session.add(
            TradeProposalRecord(
                id=11,
                correlation_id="cycle-review-1",
                proposal_sha256="b" * 64,
                instrument="EURUSD",
                decision="NO_TRADE",
                payload={"reason_codes": ["insufficient_data"]},
                created_at_utc=now,
            )
        )
        session.commit()

    first = asyncio.run(service.respond("Review this cycle", thread_id="thread-review"))
    second = asyncio.run(service.respond("Review this cycle", thread_id="thread-review"))
    assert first == second

    with service._session_factory() as session:
        records = session.scalars(
            select(SupervisorRecord).where(SupervisorRecord.record_kind == "operator_review")
        ).all()
        assert len(records) == 1
        stored = records[0]
        assert stored.stage == "completed"
        assert stored.payload["evidence_record_ids"] == ["trade_proposal:11"]
        assert stored.payload["model_version"] == "test-local-model"
