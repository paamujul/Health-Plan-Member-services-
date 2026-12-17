import asyncio
import importlib
import os
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from triage_mcp.approval import ApprovalService
from triage_mcp.audit import AuditLog
from triage_mcp.backends import MockBackend
from triage_mcp.config import load_routing, load_settings
from triage_mcp.guard import Runtime, ToolRefused
from triage_mcp.http_auth import AuthConfigError, BearerAuthMiddleware, load_key
from triage_mcp.tools import Tools

ROOT = Path(__file__).parent.parent


def live_tools(tmp_path, yaml_text="read_only: false\n"):
    cfg = tmp_path / "settings.yaml"
    cfg.write_text(yaml_text + f"audit_log_path: {tmp_path / 'a.jsonl'}\n")
    s = load_settings(str(cfg))
    rt = Runtime(s, AuditLog(s.audit_log_path), ApprovalService("s" * 32), config_path=str(cfg))
    return Tools(rt, MockBackend(), load_routing(str(ROOT / "config"))), rt, cfg


def touch(cfg, text):
    cfg.write_text(text)
    st = cfg.stat()
    os.utime(cfg, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))  # guarantee a visible mtime change


def test_kill_switch_takes_effect_without_restart(tmp_path):
    tools, rt, cfg = live_tools(tmp_path)
    assert tools.search_inbox(query="PT")
    touch(cfg, f"read_only: false\nkill_switch: true\naudit_log_path: {tmp_path / 'a.jsonl'}\n")
    with pytest.raises(ToolRefused):
        tools.search_inbox(query="PT")


def test_config_cannot_loosen_a_running_server(tmp_path):
    tools, rt, cfg = live_tools(tmp_path, "kill_switch: true\n")
    touch(cfg, f"kill_switch: false\naudit_log_path: {tmp_path / 'a.jsonl'}\n")
    with pytest.raises(ToolRefused):
        tools.search_inbox(query="PT")  # un-killing needs a restart


def test_read_only_can_be_tightened_live(tmp_path):
    tools, rt, cfg = live_tools(tmp_path)
    tools.save_report_to_onedrive(date="2026-12-09", content="x")
    touch(cfg, f"read_only: true\naudit_log_path: {tmp_path / 'a.jsonl'}\n")
    with pytest.raises(ToolRefused):
        tools.save_report_to_onedrive(date="2026-12-09", content="x")


def test_broken_or_missing_config_fails_closed_then_recovers(tmp_path):
    tools, rt, cfg = live_tools(tmp_path)
    touch(cfg, "kill_switch: [unclosed")
    with pytest.raises(ToolRefused):
        tools.search_inbox(query="PT")
    touch(cfg, f"read_only: false\naudit_log_path: {tmp_path / 'a.jsonl'}\n")
    assert tools.search_inbox(query="PT")  # fixed file recovers without a restart
    cfg.unlink()
    with pytest.raises(ToolRefused):
        tools.search_inbox(query="PT")


def test_refusal_is_audited(tmp_path):
    tools, rt, cfg = live_tools(tmp_path, "kill_switch: true\n")
    with pytest.raises(ToolRefused):
        tools.search_inbox(query="PT")
    assert '"result": "refused"' in Path(rt.audit.path).read_text()


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"hello"})


KEY = "k" * 32


def test_http_requires_matching_bearer_token():
    c = TestClient(BearerAuthMiddleware(_ok_app, KEY))
    assert c.get("/").status_code == 401
    assert c.get("/", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/", headers={"Authorization": KEY}).status_code == 401  # scheme required
    assert c.get("/", headers={"Authorization": f"Bearer {KEY}"}).text == "hello"
    assert c.get("/", headers={"Authorization": f"bearer {KEY}"}).status_code == 200


def test_http_refuses_to_start_without_strong_key():
    for env in ({}, {"MCP_API_KEY": ""}, {"MCP_API_KEY": "short"}):
        with pytest.raises(AuthConfigError):
            load_key(env)
    assert load_key({"MCP_API_KEY": KEY}) == KEY


def test_server_imports_and_registers_all_tools(monkeypatch, tmp_path):
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "s" * 32)
    monkeypatch.setenv("TRIAGE_CONFIG", str(ROOT / "config" / "settings.yaml"))
    monkeypatch.chdir(ROOT)
    from triage_mcp import server
    importlib.reload(server)
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"search_inbox", "get_email", "search_sharepoint_docs", "post_teams_approval",
                     "check_approval", "send_reply", "save_report_to_onedrive"}
