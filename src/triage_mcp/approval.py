"""Approval tokens. Minted ONLY by the Teams/Power Automate callback on the
server, never by the model. HMAC-signed, bound to draft id + exact text hash +
approver + expiry, single use."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
import uuid


class ApprovalError(Exception):
    pass


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class ApprovalService:
    def __init__(self, secret: str, ttl_seconds: int = 900):
        if len(secret) < 16:
            raise ApprovalError("approval secret too short")
        self._secret = secret.encode()
        self.ttl = ttl_seconds
        self._used: set[str] = set()
        self._lock = threading.Lock()

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._secret, body.encode(), hashlib.sha256).digest())

    def mint(self, *, draft_id: str, text: str, approver: str) -> str:
        payload = {"d": draft_id, "h": text_hash(text), "a": approver,
                   "e": int(time.time()) + self.ttl, "j": uuid.uuid4().hex}
        body = _b64(json.dumps(payload, separators=(",", ":")).encode())
        return f"{body}.{self._sign(body)}"

    def consume(self, token: str, *, draft_id: str, text: str) -> str:
        """Validate and burn the token. Returns the approver."""
        try:
            body, sig = token.split(".")
        except (ValueError, AttributeError):
            raise ApprovalError("malformed approval token")
        if not hmac.compare_digest(sig, self._sign(body)):
            raise ApprovalError("invalid approval token signature")
        try:
            p = json.loads(_unb64(body))
        except Exception:
            raise ApprovalError("malformed approval token")
        if p["e"] < time.time():
            raise ApprovalError("approval token expired")
        if p["d"] != draft_id:
            raise ApprovalError("approval token is for a different draft")
        if p["h"] != text_hash(text):
            raise ApprovalError("draft text changed after approval")
        with self._lock:
            if p["j"] in self._used:
                raise ApprovalError("approval token already used")
            self._used.add(p["j"])
        return p["a"]
