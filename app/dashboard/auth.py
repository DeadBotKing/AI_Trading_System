"""Local dashboard authentication primitives.

Sessions are stateless, HMAC-signed, short-lived, and bound to one configured
operator. Passwords are stored only as scrypt verifiers. Mutating requests use
a double-submit CSRF token returned at login and by the authenticated session
endpoint.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass
from threading import Lock
from typing import Any


class DashboardAuthConfigurationError(ValueError):
    """Raised when dashboard authentication is not configured safely."""


class DashboardAuthError(ValueError):
    """Raised when credentials, session tokens, or CSRF tokens are invalid."""


_PASSWORD_N = 16_384
_PASSWORD_R = 8
_PASSWORD_P = 1
_PASSWORD_DKLEN = 32
_SALT_BYTES = 16
_MIN_PASSWORD_LENGTH = 12
_DEFAULT_SESSION_TTL_SECONDS = 8 * 60 * 60
_SESSION_COOKIE_NAME = "ats_session"
_MAX_SESSION_TOKEN_LENGTH = 4096


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    if not value or any(
        character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        for character in value
    ):
        raise ValueError("invalid base64url component")
    padding = "=" * (-len(value) % 4)
    decoded = base64.urlsafe_b64decode(value + padding)
    if _b64encode(decoded) != value:
        raise ValueError("non-canonical base64url component")
    return decoded


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Create a portable scrypt verifier; the plaintext is never persisted."""
    if not isinstance(password, str) or len(password) < _MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must contain at least {_MIN_PASSWORD_LENGTH} characters")
    salt_bytes = salt if salt is not None else secrets.token_bytes(_SALT_BYTES)
    if len(salt_bytes) < _SALT_BYTES:
        raise ValueError("password salt must contain at least 16 bytes")
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=_PASSWORD_N,
        r=_PASSWORD_R,
        p=_PASSWORD_P,
        dklen=_PASSWORD_DKLEN,
    )
    return (
        f"scrypt${_PASSWORD_N}${_PASSWORD_R}${_PASSWORD_P}"
        f"${_b64encode(salt_bytes)}${_b64encode(digest)}"
    )


def _decode_password_verifier(verifier: str) -> tuple[bytes, bytes] | None:
    try:
        algorithm, n_raw, r_raw, p_raw, salt_raw, digest_raw = verifier.split("$")
        if (
            algorithm != "scrypt"
            or int(n_raw) != _PASSWORD_N
            or int(r_raw) != _PASSWORD_R
            or int(p_raw) != _PASSWORD_P
        ):
            return None
        salt = _b64decode(salt_raw)
        expected = _b64decode(digest_raw)
        if len(salt) < _SALT_BYTES or len(expected) != _PASSWORD_DKLEN:
            return None
        return salt, expected
    except (ValueError, TypeError, UnicodeError):
        return None


def verify_password(password: str, verifier: str) -> bool:
    """Verify only the fixed, bounded scrypt parameter set generated above."""
    decoded = _decode_password_verifier(verifier)
    if decoded is None or not isinstance(password, str):
        return False
    salt, expected = decoded
    try:
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_PASSWORD_N,
            r=_PASSWORD_R,
            p=_PASSWORD_P,
            dklen=_PASSWORD_DKLEN,
        )
    except (ValueError, TypeError, UnicodeError):
        return False
    return hmac.compare_digest(actual, expected)


@dataclass(frozen=True, slots=True)
class DashboardAuthSettings:
    username: str
    password_hash: str
    session_secret: bytes
    cookie_secure: bool = False
    session_ttl_seconds: int = _DEFAULT_SESSION_TTL_SECONDS
    max_login_attempts: int = 5
    login_window_seconds: int = 60

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str],
    ) -> DashboardAuthSettings:
        username = environ.get("DASHBOARD_USERNAME", "").strip()
        password_hash = environ.get("DASHBOARD_PASSWORD_HASH", "").strip()
        secret = environ.get("DASHBOARD_SESSION_SECRET", "").strip()
        if not username:
            raise DashboardAuthConfigurationError("DASHBOARD_USERNAME must be configured")
        if not password_hash or _decode_password_verifier(password_hash) is None:
            raise DashboardAuthConfigurationError(
                "DASHBOARD_PASSWORD_HASH must be a valid scrypt verifier"
            )
        if len(secret.encode("utf-8")) < 32:
            raise DashboardAuthConfigurationError(
                "DASHBOARD_SESSION_SECRET must contain at least 32 bytes"
            )
        secure_raw = environ.get("DASHBOARD_COOKIE_SECURE", "false").strip().lower()
        if secure_raw not in {"true", "false"}:
            raise DashboardAuthConfigurationError(
                "DASHBOARD_COOKIE_SECURE must be true or false"
            )
        return cls(
            username=username,
            password_hash=password_hash,
            session_secret=secret.encode("utf-8"),
            cookie_secure=secure_raw == "true",
        )


@dataclass(frozen=True, slots=True)
class DashboardSession:
    username: str
    csrf_token: str
    expires_at: int


class DashboardAuthenticator:
    """Verify operator credentials and issue bounded signed sessions."""

    def __init__(self, settings: DashboardAuthSettings) -> None:
        self.settings = settings
        self._attempts: dict[str, list[float]] = {}
        self._revoked_sessions: dict[str, int] = {}
        self._attempts_lock = Lock()

    def verify_credentials(self, username: str, password: str) -> bool:
        password_ok = verify_password(password, self.settings.password_hash)
        username_ok = hmac.compare_digest(
            username.encode("utf-8"),
            self.settings.username.encode("utf-8"),
        )
        return password_ok and username_ok

    def issue_session(self, *, now: int | None = None) -> tuple[str, str]:
        issued_at = int(time.time()) if now is None else now
        expires_at = issued_at + self.settings.session_ttl_seconds
        csrf_token = secrets.token_urlsafe(32)
        payload = json.dumps(
            {
                "csrf": csrf_token,
                "exp": expires_at,
                "iat": issued_at,
                "sub": self.settings.username,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        encoded = _b64encode(payload)
        signature = hmac.new(
            self.settings.session_secret,
            encoded.encode("ascii"),
            hashlib.sha256,
        ).digest()
        return f"{encoded}.{_b64encode(signature)}", csrf_token

    def verify_session(
        self,
        token: str | None,
        *,
        now: int | None = None,
    ) -> DashboardSession | None:
        if not isinstance(token, str) or not token or len(token) > _MAX_SESSION_TOKEN_LENGTH:
            return None
        try:
            encoded, signature_raw = token.split(".", 1)
            signature = _b64decode(signature_raw)
            expected = hmac.new(
                self.settings.session_secret,
                encoded.encode("ascii"),
                hashlib.sha256,
            ).digest()
            if not hmac.compare_digest(signature, expected):
                return None
            payload: Any = json.loads(_b64decode(encoded))
            if not isinstance(payload, dict):
                return None
            username = payload.get("sub")
            csrf_token = payload.get("csrf")
            issued_at = payload.get("iat")
            expires_at = payload.get("exp")
            current = int(time.time()) if now is None else now
            if (
                username != self.settings.username
                or not isinstance(csrf_token, str)
                or len(csrf_token) < 32
                or not isinstance(issued_at, int)
                or not isinstance(expires_at, int)
                or issued_at > current + 60
                or expires_at <= current
                or expires_at <= issued_at
                or expires_at - issued_at > self.settings.session_ttl_seconds
            ):
                return None
            fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()
            with self._attempts_lock:
                expired = [
                    key for key, expiry in self._revoked_sessions.items() if expiry <= current
                ]
                for key in expired:
                    del self._revoked_sessions[key]
                if fingerprint in self._revoked_sessions:
                    return None
            return DashboardSession(username, csrf_token, expires_at)
        except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
            return None

    def revoke_session(self, token: str | None) -> bool:
        """Revoke a valid session until its original expiry."""
        session = self.verify_session(token)
        if session is None or token is None:
            return False
        fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._attempts_lock:
            self._revoked_sessions[fingerprint] = session.expires_at
        return True

    def allow_login_attempt(self, client_key: str, *, now: float | None = None) -> bool:
        """Bound failed and successful login attempts per client key."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.settings.login_window_seconds
        with self._attempts_lock:
            attempts = [item for item in self._attempts.get(client_key, []) if item > cutoff]
            if len(attempts) >= self.settings.max_login_attempts:
                self._attempts[client_key] = attempts
                return False
            if client_key not in self._attempts and len(self._attempts) >= 1024:
                self._attempts = {
                    key: [item for item in values if item > cutoff]
                    for key, values in self._attempts.items()
                }
                self._attempts = {
                    key: values for key, values in self._attempts.items() if values
                }
                if len(self._attempts) >= 1024:
                    return False
            attempts.append(current)
            self._attempts[client_key] = attempts
            return True
