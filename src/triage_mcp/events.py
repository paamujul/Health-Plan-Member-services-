"""What the daily report needs beyond the audit log: drafts posted for review and questions the
documents could not answer. No email bodies are stored; question text is PII-masked."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone

from .pii import mask_text


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventStore:
    def __init__(self, db_path: str = ":memory:"):
        if db_path != ":memory:":
            os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        with self._db:
            self._db.execute("CREATE TABLE IF NOT EXISTS drafts (draft_id TEXT PRIMARY KEY, message_id TEXT, "
                             "kind TEXT, category TEXT, created TEXT)")
            self._db.execute("CREATE TABLE IF NOT EXISTS gaps (created TEXT, query TEXT)")
            self._db.execute("CREATE TABLE IF NOT EXISTS escalations (message_id TEXT PRIMARY KEY, "
                             "grievance INTEGER, reason TEXT, created TEXT)")

    def record_draft(self, draft_id: str, message_id: str, kind: str, category: str, created: str = "") -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO drafts VALUES (?,?,?,?,?)",
                             (draft_id, message_id, kind, category, created or now_iso()))

    def record_gap(self, query: str, created: str = "") -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO gaps VALUES (?,?)", (created or now_iso(), mask_text(query)[:300]))

    def record_escalation(self, message_id: str, grievance: bool, reason: str) -> None:
        """Remember the second check's verdict so every later call about this email agrees with it.
        A verdict is only ever written once: an escalation can never be undone by a later answer."""
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO escalations VALUES (?,?,?,?)",
                             (message_id, int(grievance), reason, now_iso()))

    def get_escalation(self, message_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT grievance, reason FROM escalations WHERE message_id=?",
                                   (message_id,)).fetchone()
        return None if row is None else {"grievance": bool(row[0]), "reason": row[1]}

    def drafts(self, kind: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT draft_id, message_id, category, created FROM drafts "
                                    "WHERE kind=? ORDER BY created", (kind,)).fetchall()
        return [dict(zip(("draft_id", "message_id", "category", "created"), r)) for r in rows]

    def gaps(self, start: str, end: str) -> list[str]:
        with self._lock:
            rows = self._db.execute("SELECT query FROM gaps WHERE created>=? AND created<? ORDER BY created",
                                    (start, end)).fetchall()
        return [r[0] for r in rows]
