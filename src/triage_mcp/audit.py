"""Append-only JSONL audit log with PII masking, plus pluggable extra sinks
(e.g. a SharePoint list)."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .pii import mask


class AuditLog:
    def __init__(self, path: str, sinks: list[Callable[[dict], None]] | None = None):
        self.path = Path(path)
        self.sinks = sinks or []
        self._lock = threading.Lock()

    def record(self, *, user: str, tool: str, inputs: dict, result: str,
               approver: str | None = None, detail: str = "") -> dict:
        entry = {
            "id": str(uuid.uuid4()),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user": user,
            "tool": tool,
            "inputs": mask(inputs),
            "result": mask(result),
            "approver": approver,
            "detail": mask(detail),
        }
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        for sink in self.sinks:
            try:
                sink(entry)
            except Exception:  # a failing secondary sink must never block the primary log
                pass
        return entry
