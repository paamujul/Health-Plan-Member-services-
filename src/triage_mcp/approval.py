"""Approval tokens. Minted ONLY by the Teams/Power Automate callback on the
server, never by the model. HMAC-signed, bound to draft id + exact text hash +
approver + expiry, single use."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sqlite3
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
    def __init__(self, secret: str, ttl_seconds: int = 900, db_path: str = ":memory:"):
        if len(secret) < 16:
            raise ApprovalError("approval secret too short")
        self._secret = secret.encode()
        self.ttl = ttl_seconds
        self._lock = threading.Lock()
        if db_path != ":memory:":
            import os
            os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        # Shared by the MCP server and the callback process, and survives restarts.
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        self._db.execute("CREATE TABLE IF NOT EXISTS used (jti TEXT PRIMARY KEY)")
        self._db.execute("CREATE TABLE IF NOT EXISTS decisions (draft_id TEXT PRIMARY KEY, decision TEXT, "
                         "approver TEXT, text TEXT, token TEXT, reason TEXT)")
        self._db.execute("CREATE TABLE IF NOT EXISTS requests (draft_id TEXT PRIMARY KEY, message_id TEXT)")
        self._db.commit()

    def register(self, draft_id: str, message_id: str) -> None:
        """Remember which email a draft answers. Only registered drafts can ever be approved."""
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO requests VALUES (?,?)", (draft_id, message_id))

    def _message_for(self, draft_id: str) -> str:
        with self._lock:
            row = self._db.execute("SELECT message_id FROM requests WHERE draft_id=?", (draft_id,)).fetchone()
        if not row:
            raise ApprovalError("unknown draft id")
        return row[0]

    def record_decision(self, draft_id: str, decision: str, approver: str,
                        text: str = "", token: str = "", reason: str = "") -> None:
        with self._lock:
            with self._db:
                self._db.execute("INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?)",
                                 (draft_id, decision, approver, text, token, reason))

    def get_decision(self, draft_id: str) -> dict:
        with self._lock:
            row = self._db.execute("SELECT decision, approver, text, token, reason FROM decisions "
                                   "WHERE draft_id=?", (draft_id,)).fetchone()
        if not row:
            return {"status": "pending"}
        decision, approver, text, token, reason = row
        if decision == "reject":
            return {"status": "rejected", "approver": approver, "reason": reason}
        return {"status": "approved", "approver": approver, "text": text, "approval_token": token}

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._secret, body.encode(), hashlib.sha256).digest())

    def mint(self, *, draft_id: str, text: str, approver: str) -> str:
        payload = {"d": draft_id, "h": text_hash(text), "a": approver, "m": self._message_for(draft_id),
                   "e": int(time.time()) + self.ttl, "j": uuid.uuid4().hex}
        body = _b64(json.dumps(payload, separators=(",", ":")).encode())
        return f"{body}.{self._sign(body)}"

    def consume(self, token: str, *, draft_id: str, text: str, message_id: str) -> str:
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
        if p.get("m") != message_id:
            raise ApprovalError("approval token is for a different email")
        with self._lock:
            try:
                with self._db:  # commits on success, rolls back on error (never leaves a lock held)
                    self._db.execute("INSERT INTO used VALUES (?)", (p["j"],))
            except sqlite3.IntegrityError:
                raise ApprovalError("approval token already used")
        return p["a"]
