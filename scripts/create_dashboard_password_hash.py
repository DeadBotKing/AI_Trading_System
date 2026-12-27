"""Generate a scrypt verifier for the local dashboard without echoing the password."""

from __future__ import annotations

from getpass import getpass

from app.dashboard.auth import hash_password


def main() -> int:
    password = getpass("Dashboard password (minimum 12 characters): ")
    confirmation = getpass("Confirm dashboard password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    try:
        verifier = hash_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print("\nAdd this line to your local .env file:")
    print(f"DASHBOARD_PASSWORD_HASH={verifier}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
