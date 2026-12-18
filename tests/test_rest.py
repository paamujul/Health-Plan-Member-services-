import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def ctx(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "s" * 32)
    monkeypatch.setenv("GPT_API_KEY", "gptkey")
    monkeypatch.setenv("FLOW_SHARED_KEY", "flowkey")
    monkeypatch.setenv("TRIAGE_CONFIG", "config/settings.yaml")
    monkeypatch.chdir(__import__("pathlib").Path(__file__).parent.parent)
    import importlib

    from triage_mcp import callback, rest
    importlib.reload(callback); importlib.reload(rest)
    from dataclasses import replace
    rest._rt.config_path = ""  # a running server can only be tightened from the file; tests set state directly
    rest._rt.settings = replace(rest._rt.settings, read_only=False)
    rest._rt.audit.path = tmp_path / "a.jsonl"
    return TestClient(rest.app), rest


H = {"Authorization": "Bearer gptkey"}


def test_requires_key(ctx):
    c, _ = ctx
    assert c.get("/emails/m1").status_code == 401
    assert c.get("/emails/m1", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_grievance_flagged_and_escalated(ctx):
    c, _ = ctx
    assert c.get("/emails/m2", headers=H).json()["triage"]["draft_allowed"] is False
    r = c.post("/approvals", headers=H, json={"message_id": "m2", "draft": "sorry"}).json()
    assert r["kind"] == "supervisor_escalation"


def card_key(rest, draft_id):
    """What the flow does: it takes the decision key from the card payload it was sent."""
    return next(v for v in rest._tools.backend.cards.values() if v["draft_id"] == draft_id)["decision_key"]


def test_full_approval_flow_over_rest(ctx):
    c, rest = ctx
    d = c.post("/approvals", headers=H, json={"message_id": "m1", "draft": "Yes, $30 copay.",
               "citations": [{"doc": "Silver-PPO-SBC.pdf", "page": 2}]}).json()["draft_id"]
    assert c.get(f"/approvals/{d}", headers=H).json() == {"status": "pending"}
    # send before approval is refused
    bad = {"message_id": "m1", "to": "alex@example.com", "draft_id": d, "body": "Yes, $30 copay.", "approval_token": "x"}
    assert c.post("/replies", headers=H, json=bad).status_code == 403
    # human clicks Approve in Teams -> flow calls callback
    r = c.post("/approval/callback", headers={"x-flow-key": "flowkey"},
               json={"draft_id": d, "decision": "approve", "approver": "staff@plan.org", "text": "Yes, $30 copay."})
    assert r.status_code == 403  # the flow key alone is not enough (F4)
    r = c.post("/approval/callback", headers={"x-flow-key": "flowkey"},
               json={"draft_id": d, "decision": "approve", "approver": "staff@plan.org", "text": "Yes, $30 copay.",
                     "decision_key": card_key(rest, d)})
    assert r.status_code == 200
    st = c.get(f"/approvals/{d}", headers=H).json()
    assert st["status"] == "approved" and st["approver"] == "staff@plan.org"
    ok = {**bad, "approval_token": st["approval_token"]}
    assert c.post("/replies", headers=H, json={**ok, "body": "tampered"}).status_code == 403
    # a tampered body is rejected BEFORE the token is spent, so the real send still works
    assert c.post("/replies", headers=H, json=ok).json() == {"sent": True}
    assert c.post("/replies", headers=H, json=ok).status_code == 403  # replay


def test_wrong_recipient_refused_and_spends_token(ctx):
    c, rest = ctx
    d = c.post("/approvals", headers=H, json={"message_id": "m1", "draft": "Yes.",
               "citations": [{"doc": "Silver-PPO-SBC.pdf", "page": 2}]}).json()["draft_id"]
    c.post("/approval/callback", headers={"x-flow-key": "flowkey"},
           json={"draft_id": d, "decision": "approve", "approver": "s@plan.org", "text": "Yes.",
                 "decision_key": card_key(rest, d)})
    tok = c.get(f"/approvals/{d}", headers=H).json()["approval_token"]
    req = {"message_id": "m1", "to": "evil@x.com", "draft_id": d, "body": "Yes.", "approval_token": tok}
    assert c.post("/replies", headers=H, json=req).status_code == 403
    assert c.post("/replies", headers=H, json={**req, "to": "alex@example.com"}).status_code == 403  # fail-safe: needs re-approval


def test_openapi_has_operation_ids_and_no_callback(ctx):
    c, _ = ctx
    spec = c.get("/openapi.json").json()
    ids = {op["operationId"] for p in spec["paths"].values() for op in p.values()}
    assert {"searchInbox", "getEmail", "requestApproval", "checkApproval", "sendApprovedReply"} <= ids
    assert "/approval/callback" not in spec["paths"]
