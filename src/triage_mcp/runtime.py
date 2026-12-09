from __future__ import annotations

import os

from .approval import ApprovalService
from .audit import AuditLog
from .backends import MockBackend
from .config import load_routing, load_settings
from .guard import Runtime
from .tools import Tools


def build_tools() -> tuple[Tools, Runtime]:
    settings = load_settings()
    routing = load_routing(os.path.dirname(os.environ.get("TRIAGE_CONFIG", "config/settings.yaml")) or "config")
    secret = os.environ.get("TRIAGE_APPROVAL_SECRET", "")
    approvals = ApprovalService(secret, settings.approval_ttl_seconds)
    rt = Runtime(settings=settings, audit=AuditLog(settings.audit_log_path), approvals=approvals)
    if os.environ.get("TRIAGE_BACKEND", "mock") != "mock":
        raise NotImplementedError("graph backend: see infra/README and graph_backend.py")
    return Tools(rt, MockBackend(), routing), rt
