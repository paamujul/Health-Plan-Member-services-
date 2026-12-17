import json

import pytest

from triage_mcp.approval import ApprovalError, ApprovalService
from triage_mcp.audit import AuditLog
from triage_mcp.backends import MockBackend
from triage_mcp.config import Settings, load_routing
from triage_mcp.guard import Runtime, ToolRefused
from triage_mcp.pii import mask_text
from triage_mcp.policy import PolicyError
from triage_mcp.tools import Tools

SECRET = "x" * 32


def make(tmp_path, **overrides):
    s = Settings(**{"read_only": False, "audit_log_path": str(tmp_path / "a.jsonl"), **overrides})
    rt = Runtime(s, AuditLog(s.audit_log_path), ApprovalService(SECRET))
    be = MockBackend()
    return Tools(rt, be, load_routing("config")), rt, be


def test_pii_masked():
    t = mask_text("Call 555-123-4567, john@x.com, SSN 123-45-6789, DOB 01/02/1980")
    assert "555" not in t and "john@x.com" not in t and "6789" not in t and "1980" not in t


def test_grievance_never_drafted(tmp_path):
    tools, _, _ = make(tmp_path)
    assert tools.get_email(message_id="m2")["triage"]["draft_allowed"] is False
    r = tools.post_teams_approval(message_id="m2", draft="Sorry!", citations=[{"doc": "d", "page": 1}])
    assert r["kind"] == "supervisor_escalation"


def test_benefits_flow_and_citation_required(tmp_path):
    tools, rt, be = make(tmp_path)
    hit = tools.search_sharepoint_docs(query="physical therapy covered")
    assert hit["answerable"] and hit["results"][0]["page"] == 2
    with pytest.raises(ValueError):
        tools.post_teams_approval(message_id="m1", draft="Yes", citations=[])
    r = tools.post_teams_approval(message_id="m1", draft="Yes, $30 copay (SBC p.2).",
                                  citations=[{"doc": "Silver-PPO-SBC.pdf", "page": 2}])
    tok = rt.approvals.mint(draft_id=r["draft_id"], text="Yes, $30 copay (SBC p.2).", approver="staff@plan.org")
    tools.send_reply(message_id="m1", to="alex@example.com", draft_id=r["draft_id"],
                     body="Yes, $30 copay (SBC p.2).", approval_token=tok)
    assert len(be.sent) == 1


def test_send_without_token_refused(tmp_path):
    tools, _, be = make(tmp_path)
    with pytest.raises(ToolRefused):
        tools.send_reply(message_id="m1", to="alex@example.com", draft_id="d", body="hi")
    assert not be.sent


def test_token_single_use_and_text_bound(tmp_path):
    tools, rt, be = make(tmp_path)
    rt.approvals.register("d", "m1")
    tok = rt.approvals.mint(draft_id="d", text="ok", approver="a")
    with pytest.raises(ApprovalError):
        tools.send_reply(message_id="m1", to="alex@example.com", draft_id="d", body="EDITED", approval_token=tok)
    tok = rt.approvals.mint(draft_id="d", text="ok", approver="a")
    tools.send_reply(message_id="m1", to="alex@example.com", draft_id="d", body="ok", approval_token=tok)
    with pytest.raises(ApprovalError):
        tools.send_reply(message_id="m1", to="alex@example.com", draft_id="d", body="ok", approval_token=tok)


def test_reply_only_to_sender(tmp_path):
    tools, rt, be = make(tmp_path)
    rt.approvals.register("d", "m1")
    tok = rt.approvals.mint(draft_id="d", text="ok", approver="a")
    with pytest.raises(PolicyError):
        tools.send_reply(message_id="m1", to="evil@other.com", draft_id="d", body="ok", approval_token=tok)
    assert not be.sent


def test_grievance_send_blocked_even_with_token(tmp_path):
    tools, rt, be = make(tmp_path)
    rt.approvals.register("d", "m2")
    tok = rt.approvals.mint(draft_id="d", text="ok", approver="a")
    with pytest.raises(PolicyError):
        tools.send_reply(message_id="m2", to="sam@example.com", draft_id="d", body="ok", approval_token=tok)


def test_read_only_and_kill_switch(tmp_path):
    tools, rt, _ = make(tmp_path, read_only=True)
    with pytest.raises(ToolRefused):
        tools.save_report_to_onedrive(date="2026-12-09", content="x")
    tools2, _, _ = make(tmp_path, kill_switch=True)
    with pytest.raises(ToolRefused):
        tools2.search_inbox(query="x")


def test_audit_masks_and_records_approver(tmp_path):
    tools, rt, _ = make(tmp_path)
    rt.approvals.register("d", "m1")
    tok = rt.approvals.mint(draft_id="d", text="call 555-123-4567", approver="staff@plan.org")
    tools.send_reply(message_id="m1", to="alex@example.com", draft_id="d", body="call 555-123-4567", approval_token=tok)
    lines = [json.loads(l) for l in open(rt.audit.path)]
    last = lines[-1]
    assert last["tool"] == "send_reply" and last["approver"] == "staff@plan.org"
    assert "555-123-4567" not in json.dumps(last) and "alex@example.com" not in json.dumps(last)
    assert "approval_token" not in last["inputs"]
