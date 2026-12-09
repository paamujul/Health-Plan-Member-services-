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
    approvals = ApprovalService(secret, settings.approval_ttl_seconds, settings.state_db)
    rt = Runtime(settings=settings, audit=AuditLog(settings.audit_log_path), approvals=approvals)
    if os.environ.get("TRIAGE_BACKEND", "mock") == "graph":
        from azure.identity import CertificateCredential
        from .graph_backend import GraphBackend
        cred = CertificateCredential(os.environ["AZURE_TENANT_ID"], os.environ["AZURE_CLIENT_ID"],
                                     certificate_path=os.environ["AZURE_CLIENT_CERT_PATH"])
        backend = GraphBackend(settings, cred, teams_flow_url=os.environ.get("TEAMS_FLOW_URL", ""),
                               reports_drive_id=os.environ.get("REPORTS_DRIVE_ID", ""))
    else:
        backend = MockBackend()
    return Tools(rt, backend, routing), rt
