"""Application factory for the loopback-only Master Supervisor API."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from os import environ
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.adapters.llm.openai_compatible import OpenAICompatibleNewsProvider
from app.agent_workspace.agui import create_agui_app
from app.agent_workspace.supervisor import (
    SUPERVISOR_SYSTEM_PROMPT,
    MasterSupervisorService,
)
from app.agent_workspace.web_research import WebResearchError
from app.core.settings import LocalLLMSettings
from app.dashboard.auth import DashboardAuthenticator, DashboardAuthSettings
from app.dashboard.overview import build_dashboard_overview
from app.dashboard.security import install_dashboard_security
from app.data.db import build_engine, build_session_factory


class SupervisorResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=256)
    max_results: int = Field(default=5, ge=1, le=10)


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
    session_factory = build_session_factory(engine)
    service = MasterSupervisorService(
        session_factory=session_factory,
        provider=provider,
        model_version=settings.model,
    )
    app = create_agui_app(service)

    static_directory = Path(__file__).resolve().parents[1] / "dashboard" / "static"
    if not static_directory.is_dir():
        raise RuntimeError("Dashboard static assets are missing from the application package")

    auth_settings = DashboardAuthSettings.from_env(source)
    authenticator = DashboardAuthenticator(auth_settings)
    install_dashboard_security(app, authenticator)

    @app.get("/dashboard/overview")
    def dashboard_overview() -> dict[str, Any]:
        try:
            with session_factory() as session:
                return build_dashboard_overview(session, environment=source)
        except SQLAlchemyError as exc:
            raise HTTPException(
                status_code=503,
                detail="Dashboard data is temporarily unavailable",
            ) from exc

    @app.get("/", include_in_schema=False)
    def dashboard_home() -> FileResponse:
        return FileResponse(static_directory / "index.html")

    @app.post("/supervisor/research/brief")
    async def supervisor_research_brief(request: SupervisorResearchRequest) -> dict[str, Any]:
        captured_at_utc = datetime.now(UTC)
        try:
            return service.research_and_summarize(
                request.query,
                now_utc=captured_at_utc,
                max_results=request.max_results,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except WebResearchError as exc:
            raise HTTPException(
                status_code=502,
                detail="Public web research is temporarily unavailable",
            ) from exc

    @app.post("/supervisor/research")
    async def supervisor_research(request: SupervisorResearchRequest) -> dict[str, Any]:
        captured_at_utc = datetime.now(UTC)
        try:
            evidence = service.research_web(
                request.query,
                now_utc=captured_at_utc,
                max_results=request.max_results,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except WebResearchError as exc:
            raise HTTPException(
                status_code=502,
                detail="Public web research is temporarily unavailable",
            ) from exc
        return {
            "query": request.query,
            "captured_at_utc": captured_at_utc.isoformat(),
            "results": [item.model_dump(mode="json") for item in evidence],
        }

    app.mount("/static", StaticFiles(directory=static_directory), name="dashboard-static")
    app.state.database_engine = engine
    app.state.session_factory = session_factory
    app.state.supervisor_service = service
    app.state.dashboard_authenticator = authenticator
    return app
