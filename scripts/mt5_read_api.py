"""Run the authenticated loopback-only read API for the MT5 demo terminal."""
from __future__ import annotations

import os
import secrets

from app.adapters.mt5.read_api import create_read_only_server
from scripts.mt5_common import build_read_only_client, load_local_env


def main() -> int:
    load_local_env()
    token = os.getenv("MT5_READ_API_TOKEN", "")
    if len(token) < 32:
        raise SystemExit(
            "Set MT5_READ_API_TOKEN in local .env to a random token of at least 32 characters. "
            f"Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\" "
            f"(example only: {secrets.token_urlsafe(4)})"
        )
    host = os.getenv("MT5_READ_API_HOST", "127.0.0.1")
    port = int(os.getenv("MT5_READ_API_PORT", "8765"))
    client = build_read_only_client()
    server = None
    try:
        client.connect()
        server = create_read_only_server(
            client, access_token=token, host=host, port=port
        )
        print(f"MT5 read-only API listening on http://{host}:{server.server_address[1]}")
        print("Only authenticated GET requests are supported. Press Ctrl+C to stop.")
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        if server is not None:
            server.server_close()
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
