"""Mirror audit entries into the SharePoint list (see infra/New-AuditList.ps1).

The local JSONL file stays the source of truth and is written first. This sink only copies, in the
background, in batches of up to 20 via Graph $batch, so a slow or failing SharePoint can never block a tool
or lose an entry: entries that still fail after retries go to a dead-letter file for replay.

Retries after an ambiguous failure can create a duplicate list row; every row carries EntryId so
auditors can dedupe."""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

MAX_TEXT = 30000  # list multi-line columns have a hard limit; truncate visibly rather than fail


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + " …[truncated]"


def to_fields(entry: dict) -> dict:
    return {
        "Title": entry["tool"],
        "Timestamp": entry["timestamp"],
        "User": entry["user"] or "",
        "Tool": entry["tool"],
        "Inputs": _clip(json.dumps(entry["inputs"], ensure_ascii=False, default=str)),
        "Result": entry["result"],
        "Approver": entry.get("approver") or "",
        "Detail": _clip(entry.get("detail") or ""),
        "EntryId": entry["id"],
    }


class SharePointAuditSink:
    def __init__(self, request: Callable, site_url: str, list_name: str, deadletter_path: str, *,
                 batch_size: int = 20, max_attempts: int = 4, max_queue: int = 10000,
                 sleep: Callable[[float], None] = time.sleep, start: bool = True):
        self.request, self.site_url, self.list_name = request, site_url, list_name
        self.deadletter = Path(deadletter_path)
        self.batch_size, self.max_attempts, self.sleep = min(batch_size, 20), max_attempts, sleep
        self._q: queue.Queue = queue.Queue(maxsize=max_queue)
        self._items_url: str | None = None
        if start:
            threading.Thread(target=self._run, daemon=True, name="audit-sharepoint-sink").start()

    # called by AuditLog.record(); must never block or raise
    def __call__(self, entry: dict) -> None:
        try:
            self._q.put_nowait(entry)
        except queue.Full:
            self._dead_letter([entry], "queue full")

    def flush(self, timeout: float = 30) -> None:
        """Wait until everything queued so far has been sent or dead-lettered."""
        done = threading.Event()
        threading.Thread(target=lambda: (self._q.join(), done.set()), daemon=True).start()
        done.wait(timeout)

    def _run(self) -> None:
        while True:
            batch = [self._q.get()]
            while len(batch) < self.batch_size:
                try:
                    batch.append(self._q.get(timeout=0.2))
                except queue.Empty:
                    break
            try:
                self._send(batch)
            finally:
                for _ in batch:
                    self._q.task_done()

    def _resolve_items_url(self) -> str:
        if self._items_url is None:
            u = urlparse(self.site_url)
            site = self.request("GET", f"https://graph.microsoft.com/v1.0/sites/{u.netloc}:{u.path}").json()["id"]
            lists = self.request("GET", f"https://graph.microsoft.com/v1.0/sites/{site}/lists",
                                 params={"$filter": f"displayName eq '{self.list_name}'"}).json()["value"]
            if not lists:
                raise RuntimeError("audit list not found")
            self._items_url = f"/sites/{site}/lists/{lists[0]['id']}/items"
        return self._items_url

    def _send(self, batch: list[dict]) -> None:
        pending = batch
        reason = "unknown"
        for attempt in range(self.max_attempts):
            try:
                url = self._resolve_items_url()
                reqs = [{"id": str(i), "method": "POST", "url": url,
                         "headers": {"Content-Type": "application/json"},
                         "body": {"fields": to_fields(e)}} for i, e in enumerate(pending)]
                resp = self.request("POST", "https://graph.microsoft.com/v1.0/$batch", json={"requests": reqs})
                status = {int(r["id"]): r["status"] for r in resp.json()["responses"]}
                failed = [e for i, e in enumerate(pending) if status.get(i, 500) >= 300]
                reason = "graph rejected entries"
            except Exception as exc:  # network, auth, throttling, list missing: retry the whole batch
                failed, reason = pending, type(exc).__name__
            if not failed:
                return
            pending = failed
            if attempt < self.max_attempts - 1:
                self.sleep(min(2 ** attempt, 30))
        self._dead_letter(pending, reason)

    def _dead_letter(self, entries: list[dict], reason: str) -> None:
        try:
            self.deadletter.parent.mkdir(parents=True, exist_ok=True)
            with self.deadletter.open("a", encoding="utf-8") as f:
                for e in entries:
                    f.write(json.dumps({"reason": reason, "entry": e}, default=str) + "\n")
        except OSError:
            pass  # the primary JSONL log already has these entries
