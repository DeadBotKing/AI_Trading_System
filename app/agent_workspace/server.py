"""Application factory for the loopback-only Master Supervisor API."""

from __future__ import annotations

from collections.abc import Mapping
from os import environ

from fastapi import FastAPI
from sqlalchemy.engine import make_url

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agent_workspace.agui import create_agui_app
from app.agent_workspace.supervisor import (
    SUPERVISOR_SYSTEM_PROMPT,
    MasterSupervisorService,
)
from app.core.settings import LocalLLMSettings
from app.data.db import build_engine, build_session_factory


def create_app(environment: Mapping[str, str] | None = None) -> FastAPI:
    """Build the operator API from explicit local PostgreSQL and LLM settings."""
    source = environ if environment is None else environment
    database_url = source.get("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL must be configured for the operator workspace")
    database_host = make_url(database_url).host
    if database_host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("DATABASE_URL must point to a loopback PostgreSQL server")

    settings = LocalLLMSettings.from_env(source)
    engine = build_engine(database_url)
    provider = OpenAICompatibleNewsProvider(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        timeout_seconds=settings.timeout_seconds,
        system_prompt=SUPERVISOR_SYSTEM_PROMPT,
    )
    service = MasterSupervisorService(
        session_factory=build_session_factory(engine),
        provider=provider,
        model_version=settings.model,
    )
    app = create_agui_app(service)
    app.state.database_engine = engine
    app.state.supervisor_service = service
    return app
