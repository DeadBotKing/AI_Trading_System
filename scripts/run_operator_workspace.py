"""Start the authenticated local operator workspace."""

from __future__ import annotations

import ipaddress
import os

import uvicorn
from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    host = os.environ.get("APP_HOST", "127.0.0.1").strip()
    try:
        if not ipaddress.ip_address(host).is_loopback:
            raise SystemExit("APP_HOST must be a loopback address; LAN binding is disabled in v1.")
    except ValueError as exc:
        raise SystemExit("APP_HOST must be a valid loopback IP address.") from exc
    try:
        port = int(os.environ.get("APP_PORT", "8000"))
    except ValueError as exc:
        raise SystemExit("APP_PORT must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise SystemExit("APP_PORT must be between 1 and 65535.")
    uvicorn.run(
        "app.agent_workspace.server:create_app",
        factory=True,
        host=host,
        port=port,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
