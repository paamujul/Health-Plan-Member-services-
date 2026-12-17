import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "s" * 32)
    monkeypatch.setenv("FLOW_SHARED_KEY", "flowkey")
    monkeypatch.setenv("TRIAGE_CONFIG", "config/settings.yaml")
    monkeypatch.chdir(__import__("pathlib").Path(__file__).parent.parent)
    import importlib

    from triage_mcp import callback
    importlib.reload(callback)
    monkeypatch.setattr(callback._rt.audit, "path", tmp_path / "a.jsonl")
    return TestClient(callback.app), callback


H = {"x-flow-key": "flowkey"}
D = {"draft_id": "d1", "decision": "approve", "approver": "staff@plan.org", "text": "ok"}


def test_bad_key_rejected(client):
    c, _ = client
    assert c.post("/approval/callback", json=D, headers={"x-flow-key": "nope"}).status_code == 401
    assert c.post("/approval/callback", json=D).status_code == 401


def test_approve_mints_token_bound_to_text(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    tok = c.post("/approval/callback", json=D, headers=H).json()["approval_token"]
    assert mod._rt.approvals.consume(tok, draft_id="d1", text="ok", message_id="m1") == "staff@plan.org"


def test_reject_returns_no_token(client):
    c, _ = client
    r = c.post("/approval/callback", json={**D, "decision": "reject", "text": "", "reason": "wrong plan"}, headers=H)
    assert r.json() == {"status": "rejected"}


def test_approve_without_text_and_unknown_decision(client):
    c, _ = client
    assert c.post("/approval/callback", json={**D, "text": ""}, headers=H).status_code == 400
    assert c.post("/approval/callback", json={**D, "decision": "yolo"}, headers=H).status_code == 400


def test_kill_switch_blocks_minting(client):
    c, mod = client
    from dataclasses import replace
    mod._rt.settings = replace(mod._rt.settings, kill_switch=True)
    assert c.post("/approval/callback", json=D, headers=H).status_code == 503
