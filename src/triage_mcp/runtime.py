from __future__ import annotations

import atexit
import os

from .approval import ApprovalService
from .audit import AuditLog
from .backends import MockBackend
from .config import ConfigError, load_routing, load_settings
from .events import EventStore
from .guard import Runtime
from .plans import load_plans
from .tools import Tools


def build_tools() -> tuple[Tools, Runtime]:
    settings = load_settings()
    routing = load_routing(os.path.dirname(os.environ.get("TRIAGE_CONFIG", "config/settings.yaml")) or "config")
    secret = os.environ.get("TRIAGE_APPROVAL_SECRET", "")
    approvals = ApprovalService(secret, settings.approval_ttl_seconds, settings.state_db)
    sinks = []
    if os.environ.get("TRIAGE_BACKEND", "mock") == "graph":
        if not settings.approvers:
            raise ConfigError("approvers must list who may approve drafts when TRIAGE_BACKEND=graph")
        from azure.identity import CertificateCredential

        from .audit_sink import SharePointAuditSink
        from .graph_backend import GraphBackend
        cred = CertificateCredential(os.environ["AZURE_TENANT_ID"], os.environ["AZURE_CLIENT_ID"],
                                     certificate_path=os.environ["AZURE_CLIENT_CERT_PATH"])
        backend = GraphBackend(settings, cred, teams_flow_url=os.environ.get("TEAMS_FLOW_URL", ""),
                               reports_drive_id=os.environ.get("REPORTS_DRIVE_ID", ""))
        if settings.ops_site:
            log_dir = os.path.dirname(settings.audit_log_path) or "."
            sink = SharePointAuditSink(backend.request, settings.ops_site, settings.audit_list_name,
                                       deadletter_path=os.path.join(log_dir, "audit.deadletter.jsonl"))
            atexit.register(sink.flush)
            sinks.append(sink)
    else:
        backend = MockBackend()
    rt = Runtime(settings=settings, audit=AuditLog(settings.audit_log_path, sinks), approvals=approvals,
                 config_path=os.environ.get("TRIAGE_CONFIG", "config/settings.yaml"),
                 events=EventStore(settings.state_db))
    checker = None
    if settings.grievance_check:
        from .escalation import GrievanceChecker
        checker = GrievanceChecker(model=settings.grievance_model)  # no API key: refuses to start
    # Required, not optional: without it nothing would stop one plan's benefits being quoted to another's member.
    plans = load_plans(os.path.dirname(os.environ.get("TRIAGE_CONFIG", "config/settings.yaml")) or "config")
    return Tools(rt, backend, routing, checker, plans), rt
