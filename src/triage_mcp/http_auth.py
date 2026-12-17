"""Bearer-token protection for the MCP server's HTTP transport.

stdio needs no auth (the client launches the process). HTTP is reachable over a network, so it refuses to
start without a strong MCP_API_KEY and rejects every request that does not carry it."""
from __future__ import annotations

import hmac
import os

MIN_KEY_LENGTH = 24


class AuthConfigError(Exception):
    pass


def load_key(env: dict | None = None) -> str:
    key = (env if env is not None else os.environ).get("MCP_API_KEY", "")
    if len(key) < MIN_KEY_LENGTH:
        raise AuthConfigError(
            f"MCP_API_KEY must be set to at least {MIN_KEY_LENGTH} characters to serve over HTTP "
            "(generate one with: openssl rand -hex 32)")
    return key


class BearerAuthMiddleware:
    """Pure ASGI middleware so it also protects streaming responses."""

    def __init__(self, app, key: str):
        self.app, self._key = app, key.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        given = headers.get(b"authorization", b"").decode("latin-1")
        token = given[7:].strip().encode() if given[:7].lower() == "bearer " else b""
        if not hmac.compare_digest(token, self._key):
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
            return
        await self.app(scope, receive, send)
