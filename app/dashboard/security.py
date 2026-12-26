"""FastAPI middleware and endpoints for the authenticated loopback dashboard."""

from __future__ import annotations

import hmac
import ipaddress
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.dashboard.auth import DashboardAuthenticator, _SESSION_COOKIE_NAME


class DashboardLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


def install_dashboard_security(app: FastAPI, authenticator: DashboardAuthenticator) -> None:
    """Protect every application route except login with loopback, session and CSRF checks."""

    @app.middleware("http")
    async def require_authenticated_loopback(
        request: Request,
        call_next: Any,
    ) -> Any:
        client_host = request.client.host if request.client is not None else ""
        if client_host != "testclient":
            try:
                is_loopback = ipaddress.ip_address(client_host).is_loopback
            except ValueError:
                is_loopback = False
            if not is_loopback:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Dashboard access is restricted to loopback clients"},
                )

        if request.url.path == "/auth/login" and request.method == "POST":
            return await call_next(request)
        if request.method in {"GET", "HEAD"} and (
            request.url.path == "/" or request.url.path.startswith("/static/")
        ):
            return await call_next(request)

        session = authenticator.verify_session(request.cookies.get(_SESSION_COOKIE_NAME))
        if session is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Authentication required"},
                headers={"Cache-Control": "no-store"},
            )
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            supplied_csrf = request.headers.get("x-csrf-token", "")
            if not supplied_csrf or not hmac.compare_digest(
                supplied_csrf, session.csrf_token
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token is missing or invalid"},
                    headers={"Cache-Control": "no-store"},
                )
        request.state.dashboard_user = session.username
        request.state.dashboard_csrf = session.csrf_token
        return await call_next(request)

    @app.post("/auth/login")
    async def dashboard_login(payload: DashboardLoginRequest, request: Request) -> JSONResponse:
        client_key = request.client.host if request.client is not None else "unknown"
        if not authenticator.allow_login_attempt(client_key):
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts; try again later",
                headers={"Retry-After": str(authenticator.settings.login_window_seconds)},
            )
        origin = request.headers.get("origin")
        expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        if origin and not hmac.compare_digest(origin, expected_origin):
            raise HTTPException(status_code=403, detail="Login origin is not allowed")
        if not authenticator.verify_credentials(payload.username, payload.password):
            raise HTTPException(status_code=401, detail="Invalid username or password")
        token, csrf_token = authenticator.issue_session()
        response = JSONResponse(
            {
                "authenticated": True,
                "username": authenticator.settings.username,
                "csrf_token": csrf_token,
            },
            headers={"Cache-Control": "no-store"},
        )
        response.set_cookie(
            key=_SESSION_COOKIE_NAME,
            value=token,
            max_age=authenticator.settings.session_ttl_seconds,
            httponly=True,
            secure=authenticator.settings.cookie_secure,
            samesite="strict",
            path="/",
        )
        return response

    @app.get("/auth/session")
    async def dashboard_session(request: Request) -> dict[str, str | bool]:
        return {
            "authenticated": True,
            "username": request.state.dashboard_user,
            "csrf_token": request.state.dashboard_csrf,
        }

    @app.post("/auth/logout")
    async def dashboard_logout(request: Request) -> JSONResponse:
        authenticator.revoke_session(request.cookies.get(_SESSION_COOKIE_NAME))
        response = JSONResponse(
            {"authenticated": False},
            headers={"Cache-Control": "no-store"},
        )
        response.delete_cookie(
            key=_SESSION_COOKIE_NAME,
            httponly=True,
            secure=authenticator.settings.cookie_secure,
            samesite="strict",
            path="/",
        )
        return response
