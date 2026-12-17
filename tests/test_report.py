from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from triage_mcp.approval import ApprovalService
from triage_mcp.audit import AuditLog
from triage_mcp.backends import MockBackend
from triage_mcp.config import Settings, load_routing
from triage_mcp.events import EventStore
from triage_mcp.graph_backend import GraphBackend, GraphError
from triage_mcp.guard import Runtime, ToolRefused
from triage_mcp.report import build_report, run
from triage_mcp.tools import Tools


def make(tmp_path, **overrides):
    s = Settings(**{"read_only": False, "audit_log_path": str(tmp_path / "a.jsonl"), **overrides})
    rt = Runtime(s, AuditLog(s.audit_log_path), ApprovalService("x" * 32), events=EventStore())
    be = MockBackend()
    return Tools(rt, be, load_routing("config")), rt, be


def today():
    return datetime.now(timezone.utc).date()


def test_report_covers_all_four_sections(tmp_path):
    tools, rt, _ = make(tmp_path)
    cite = [{"doc": "Silver-PPO-SBC.pdf", "page": 2}]
    pending = tools.post_teams_approval(message_id="m1", draft="Yes.", citations=cite)["draft_id"]
    decided = tools.post_teams_approval(message_id="m3", draft="Sure.", citations=cite)["draft_id"]
    rt.approvals.record_decision(decided, "reject", "staff@plan.org")
    tools.post_teams_approval(message_id="m2", draft="", citations=[])
    tools.search_sharepoint_docs(query="acupuncture sessions")

    r = build_report(tools, today())
    assert "| benefits_question | 1 |" in r and "| complaint_grievance | 1 |" in r
    assert "| id_card_request | 1 |" in r and "| claim_status | 0 |" in r and "| **Total** | **3** |" in r
    assert "Waiting on approval (1)" in r and pending in r and decided not in r
    assert "Grievances escalated, last 30 days (1)" in r and "message `m2`" in r
    assert "- acupuncture sessions (x1)" in r


def test_answered_questions_are_not_gaps(tmp_path):
    tools, _, _ = make(tmp_path)
    tools.search_sharepoint_docs(query="physical therapy covered")
    assert "could not answer (0)" in build_report(tools, today())


def test_email_derived_text_is_masked_and_defanged(tmp_path):
    tools, _, _ = make(tmp_path)
    tools.search_sharepoint_docs(query="zzz [click](https://evil.example) 555-123-4567\n# Fake heading")
    r = build_report(tools, today())
    assert "evil.example" not in r and "555-123-4567" not in r and "\n# Fake" not in r


def test_old_grievances_and_other_days_gaps_excluded(tmp_path):
    tools, rt, _ = make(tmp_path)
    old = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    rt.events.record_draft("d-old", "m2", "supervisor_escalation", "complaint_grievance", created=old)
    rt.events.record_gap("old question", created=old)
    r = build_report(tools, today())
    assert "last 30 days (0)" in r and "old question" not in r


def test_run_saves_report(tmp_path):
    tools, _, be = make(tmp_path)
    assert run(tools, date(2026, 12, 16)) == "Reports/triage-2026-12-16.md"
    assert be.files["Reports/triage-2026-12-16.md"].startswith("# Member inbox report: 2026-12-16")


@pytest.mark.parametrize("kwargs,overrides", [({"dry_run": True}, {}), ({}, {"read_only": True})])
def test_dry_run_and_read_only_print_without_saving(tmp_path, capsys, kwargs, overrides):
    tools, _, be = make(tmp_path, **overrides)
    assert run(tools, today(), **kwargs) == "" and be.files == {}
    assert "# Member inbox report" in capsys.readouterr().out


def test_kill_switch_stops_report_before_reading_mail(tmp_path):
    tools, _, be = make(tmp_path, kill_switch=True)
    be.list_received = lambda *a: pytest.fail("mail was read")
    with pytest.raises(ToolRefused):
        run(tools, today())


class Cred:
    def get_token(self, scope):
        class T:
            token = "t"
        return T()


def graph(handler):
    s = Settings(mailbox="ms@plan.org")
    return GraphBackend(s, Cred(), client=httpx.Client(transport=httpx.MockTransport(handler)))


def mail(i):
    return {"id": f"g{i}", "subject": "s", "body": {"content": "b"}}


def test_graph_list_received_follows_pages():
    nxt = "https://graph.microsoft.com/v1.0/users/ms@plan.org/mailFolders/inbox/messages?$skip=1"

    def h(req):
        if "skip" in str(req.url):
            return httpx.Response(200, json={"value": [mail(2)]})
        assert "receivedDateTime ge" in req.url.params["$filter"]
        return httpx.Response(200, json={"value": [mail(1)], "@odata.nextLink": nxt})

    out = graph(h).list_received("2026-12-16T00:00:00Z", "2026-12-17T00:00:00Z")
    assert [m["id"] for m in out] == ["g1", "g2"]


def test_graph_never_sends_token_to_foreign_paging_link():
    b = graph(lambda r: httpx.Response(200, json={"value": [], "@odata.nextLink": "https://evil.example/x"}))
    with pytest.raises(GraphError):
        b.list_received("a", "b")
