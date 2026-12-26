from __future__ import annotations

from fastapi import FastAPI
import pytest
from fastapi.testclient import TestClient

from app.dashboard.auth import (
    DashboardAuthConfigurationError,
    DashboardAuthSettings,
    DashboardAuthenticator,
    hash_password,
    verify_password,
)
from app.dashboard.security import install_dashboard_security


USERNAME = "local-operator"
PASSWORD = "a-long-local-password-2026"


def _authenticator(*, attempts: int = 5) -> DashboardAuthenticator:
    return DashboardAuthenticator(
        DashboardAuthSettings(
            username=USERNAME,
            password_hash=hash_password(PASSWORD, salt=b"dashboard-test-salt"),
            session_secret=b"test-session-secret-that-is-at-least-32-bytes",
            max_login_attempts=attempts,
            login_window_seconds=60,
        )
    )


def _client(authenticator: DashboardAuthenticator) -> TestClient:
    app = FastAPI()
    install_dashboard_security(app, authenticator)

    @app.get("/")
    async def public_login_shell() -> dict[str, bool]:
        return {"login": True}

    @app.get("/static/app.js")
    async def public_static_asset() -> dict[str, bool]:
        return {"asset": True}

    @app.get("/private")
    async def private_endpoint() -> dict[str, str]:
        return {"status": "private"}

    @app.post("/mutate")
    async def mutate_endpoint() -> dict[str, str]:
        return {"status": "updated"}

    return TestClient(app)


def test_password_hash_uses_scrypt_and_verifies_without_plaintext_storage() -> None:
    verifier = hash_password(PASSWORD, salt=b"dashboard-test-salt")
    assert verifier.startswith("scrypt$16384$8$1$")
    assert PASSWORD not in verifier
    assert verify_password(PASSWORD, verifier)
    assert not verify_password("wrong-password", verifier)


def test_dashboard_requires_login_and_csrf_for_mutating_requests() -> None:
    authenticator = _authenticator()
    assert not authenticator.verify_credentials("مهرشاد", PASSWORD)
    client = _client(authenticator)
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/auth/session").status_code == 401
    assert client.get("/private").status_code == 401
    assert client.post("/mutate").status_code == 401

    login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    csrf_token = login.json()["csrf_token"]
    cookie = login.cookies.get("ats_session")
    assert cookie
    assert login.cookies.get("ats_session") == cookie
    assert "httponly" in login.headers.get("set-cookie", "").lower()
    assert "samesite=strict" in login.headers.get("set-cookie", "").lower()

    session = client.get("/auth/session")
    assert session.status_code == 200
    assert session.json()["username"] == USERNAME
    assert session.json()["csrf_token"] == csrf_token

    assert client.post("/mutate").status_code == 403
    updated = client.post("/mutate", headers={"X-CSRF-Token": csrf_token})
    assert updated.status_code == 200
    assert updated.json() == {"status": "updated"}


def test_dashboard_rejects_invalid_credentials_and_rate_limits_attempts() -> None:
    client = _client(_authenticator(attempts=2))
    invalid = {"username": USERNAME, "password": "incorrect-password"}
    assert client.post("/auth/login", json=invalid).status_code == 401
    assert client.post("/auth/login", json=invalid).status_code == 401
    limited = client.post(
        "/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
    )
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"


def test_dashboard_logout_revokes_cookie_from_client() -> None:
    client = _client(_authenticator())
    login = client.post("/auth/login", json={"username": USERNAME, "password": PASSWORD})
    csrf_token = login.json()["csrf_token"]
    session_cookie = login.cookies.get("ats_session")
    assert session_cookie
    logout = client.post("/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert logout.status_code == 200
    assert logout.json() == {"authenticated": False}
    assert client.get("/private").status_code == 401
    assert client.get("/private", cookies={"ats_session": session_cookie}).status_code == 401


def test_session_signature_expiry_and_revocation_are_verified() -> None:
    authenticator = _authenticator()
    token, _ = authenticator.issue_session(now=1_000)
    assert authenticator.verify_session(token, now=1_001) is not None
    assert authenticator.verify_session(token, now=1_000 + 8 * 60 * 60) is None
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert authenticator.verify_session(tampered, now=1_001) is None

    revocation_token, _ = authenticator.issue_session()
    assert authenticator.revoke_session(revocation_token)
    assert authenticator.verify_session(revocation_token) is None


def test_password_hash_rejects_weak_passwords_and_unbounded_parameters() -> None:
    with pytest.raises(ValueError, match="at least 12"):
        hash_password("short")
    assert not verify_password(PASSWORD, "scrypt$999999999$8$1$bad$bad")



def test_dashboard_auth_settings_validate_required_secrets() -> None:
    verifier = hash_password(PASSWORD, salt=b"dashboard-test-salt")
    settings = DashboardAuthSettings.from_env(
        {
            "DASHBOARD_USERNAME": USERNAME,
            "DASHBOARD_PASSWORD_HASH": verifier,
            "DASHBOARD_SESSION_SECRET": "a" * 48,
            "DASHBOARD_COOKIE_SECURE": "false",
        }
    )
    assert settings.username == USERNAME
    assert settings.cookie_secure is False

    with pytest.raises(DashboardAuthConfigurationError, match="SESSION_SECRET"):
        DashboardAuthSettings.from_env(
            {
                "DASHBOARD_USERNAME": USERNAME,
                "DASHBOARD_PASSWORD_HASH": verifier,
                "DASHBOARD_SESSION_SECRET": "short",
            }
        )

    with pytest.raises(DashboardAuthConfigurationError, match="PASSWORD_HASH"):
        DashboardAuthSettings.from_env(
            {
                "DASHBOARD_USERNAME": USERNAME,
                "DASHBOARD_PASSWORD_HASH": "plaintext",
                "DASHBOARD_SESSION_SECRET": "a" * 48,
            }
        )



def test_dashboard_login_rejects_cross_origin_post() -> None:
    client = _client(_authenticator())
    response = client.post(
        "/auth/login",
        headers={"Origin": "https://attacker.example"},
        json={"username": USERNAME, "password": PASSWORD},
    )
    assert response.status_code == 403
