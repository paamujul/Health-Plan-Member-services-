import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "s" * 32)
    monkeypatch.setenv("FLOW_SHARED_KEY", "flowkey")
    root = __import__("pathlib").Path(__file__).parent.parent
    # Own copy of the config with its own state database: these tests reuse draft ids like "d1", and a draft
    # can only be decided once, so they must not share logs/state.db with other tests or earlier runs.
    shutil = __import__("shutil")
    shutil.copytree(root / "config", tmp_path / "config")
    cfg = tmp_path / "config" / "settings.yaml"
    cfg.write_text(cfg.read_text().replace("logs/state.db", str(tmp_path / "state.db"))
                   .replace("logs/audit.jsonl", str(tmp_path / "audit.jsonl")))
    monkeypatch.setenv("TRIAGE_CONFIG", str(cfg))
    monkeypatch.chdir(root)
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


def body(mod, draft_id="d1", **over):
    """What the flow sends: the decision key it received in the card payload comes back with the decision."""
    return {**D, "draft_id": draft_id, "decision_key": mod._rt.approvals.decision_key(draft_id), **over}


def test_approve_mints_token_bound_to_text(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    tok = c.post("/approval/callback", json=body(mod), headers=H).json()["approval_token"]
    assert mod._rt.approvals.consume(tok, draft_id="d1", text="ok", message_id="m1") == "staff@plan.org"


def test_reject_returns_no_token(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    r = c.post("/approval/callback", json=body(mod, decision="reject", text="", reason="wrong plan"), headers=H)
    assert r.json() == {"status": "rejected"}


def test_approve_without_text_and_unknown_decision(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    assert c.post("/approval/callback", json=body(mod, text=""), headers=H).status_code == 400
    assert c.post("/approval/callback", json=body(mod, decision="yolo"), headers=H).status_code == 400


def test_kill_switch_blocks_minting(client):
    c, mod = client
    from dataclasses import replace
    mod._rt.settings = replace(mod._rt.settings, kill_switch=True)
    assert c.post("/approval/callback", json=body(mod), headers=H).status_code == 503


# ---- F4: the shared flow key alone must not decide anything
def audit_text(mod):
    return mod._rt.audit.path.read_text()


def test_flow_key_alone_cannot_decide_a_draft(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    no_key = {k: v for k, v in body(mod).items() if k != "decision_key"}
    assert c.post("/approval/callback", json=no_key, headers=H).status_code == 403
    assert c.post("/approval/callback", json={**no_key, "decision_key": "guess"}, headers=H).status_code == 403
    # another draft's key is no use either
    mod._rt.approvals.register("d2", "m2")
    other = {**no_key, "decision_key": mod._rt.approvals.decision_key("d2")}
    assert c.post("/approval/callback", json=other, headers=H).status_code == 403
    assert mod._rt.approvals.get_decision("d1") == {"status": "pending"}
    assert audit_text(mod).count('"refused"') == 3 and "decision key" in audit_text(mod)


def test_unregistered_draft_is_refused_even_with_a_valid_looking_key(client):
    c, mod = client
    r = c.post("/approval/callback", json=body(mod, draft_id="made-up"), headers=H)
    assert r.status_code == 404 and mod._rt.approvals.get_decision("made-up") == {"status": "pending"}


def test_a_draft_is_decided_once(client):
    c, mod = client
    mod._rt.approvals.register("d1", "m1")
    assert c.post("/approval/callback", json=body(mod, decision="reject", text=""), headers=H).status_code == 200
    # a rejection cannot be turned into an approval, and an approval cannot be replaced by different text
    assert c.post("/approval/callback", json=body(mod), headers=H).status_code == 409
    assert mod._rt.approvals.get_decision("d1")["status"] == "rejected"
    mod._rt.approvals.register("d3", "m3")
    assert c.post("/approval/callback", json=body(mod, "d3"), headers=H).status_code == 200
    assert c.post("/approval/callback", json=body(mod, "d3", text="send me money"), headers=H).status_code == 409
    assert mod._rt.approvals.get_decision("d3")["text"] == "ok"


def test_only_listed_approvers_may_decide(client):
    c, mod = client
    from dataclasses import replace
    mod._rt.settings = replace(mod._rt.settings, approvers=("staff@plan.org", "lead@plan.org"))
    mod._rt.approvals.register("d1", "m1")
    r = c.post("/approval/callback", json=body(mod, approver="intruder@evil.com"), headers=H)
    assert r.status_code == 403 and mod._rt.approvals.get_decision("d1") == {"status": "pending"}
    assert "approvers list" in audit_text(mod)
    ok = c.post("/approval/callback", json=body(mod, approver="  Staff@Plan.org "), headers=H)  # case and spaces
    assert ok.status_code == 200 and "approval_token" in ok.json()


def test_empty_approvers_list_means_anyone_for_the_demo(client):
    c, mod = client
    assert mod._rt.settings.approvers == ()
    mod._rt.approvals.register("d1", "m1")
    assert c.post("/approval/callback", json=body(mod, approver="anyone@x.org"), headers=H).status_code == 200


def test_decision_key_never_reaches_the_ai_client_or_the_logs(client):
    _, mod = client
    from triage_mcp.backends import MockBackend
    from triage_mcp.tools import Tools
    be = MockBackend()
    mod._rt.settings = __import__("dataclasses").replace(mod._rt.settings, read_only=False)
    tools = Tools(mod._rt, be, mod._tools.routing, plans=mod._tools.plans)
    r = tools.post_teams_approval(message_id="m1", draft="Yes, $30 copay.",
                                  citations=[{"doc": "Silver-PPO-SBC.pdf", "page": 2}])
    key = mod._rt.approvals.decision_key(r["draft_id"])
    assert next(iter(be.cards.values()))["decision_key"] == key  # the flow gets it
    assert key not in str(r) and key not in audit_text(mod)  # the AI client and the audit log do not
    esc = tools.post_teams_approval(message_id="m2", draft="", citations=[], kind="supervisor_escalation")
    assert "decision_key" not in list(be.cards.values())[-1] and esc["kind"] == "supervisor_escalation"


def test_settings_validate_approvers_and_graph_backend_requires_them(tmp_path, monkeypatch):
    from triage_mcp.config import ConfigError, load_settings
    from triage_mcp.runtime import build_tools
    cfg = tmp_path / "settings.yaml"
    cfg.write_text("approvers: [Lead@Plan.org, staff@plan.org, staff@plan.org]\n")
    assert load_settings(str(cfg)).approvers == ("lead@plan.org", "staff@plan.org")
    for bad in ("approvers: staff@plan.org\n", "approvers: [nobody]\n", "approvers: [1]\n"):
        cfg.write_text(bad)
        with pytest.raises(ConfigError):
            load_settings(str(cfg))
    cfg.write_text("read_only: true\n")
    for name in ("routing.yaml", "categories.yaml", "plans.yaml"):
        (tmp_path / name).write_text((__import__("pathlib").Path("config") / name).read_text())
    monkeypatch.setenv("TRIAGE_CONFIG", str(cfg))
    monkeypatch.setenv("TRIAGE_BACKEND", "graph")
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "x" * 32)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigError, match="approvers"):
        build_tools()
