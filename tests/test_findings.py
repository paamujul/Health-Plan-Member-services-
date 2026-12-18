"""Regression tests for threat-model findings F1-F3."""
import json

import pytest

from triage_mcp.approval import ApprovalError, ApprovalService
from triage_mcp.audit import AuditLog
from triage_mcp.backends import MockBackend
from triage_mcp.config import Settings, load_routing
from triage_mcp.drafter import DraftRejected
from triage_mcp.guard import Runtime
from triage_mcp.tools import Tools

CITE = [{"doc": "Silver-PPO-SBC.pdf", "page": 2}]


def make(tmp_path):
    s = Settings(read_only=False, audit_log_path=str(tmp_path / "a.jsonl"))
    rt = Runtime(s, AuditLog(s.audit_log_path), ApprovalService("x" * 32))
    be = MockBackend()
    be.messages["m9"] = {"id": "m9", "from": "other@example.com", "subject": "q", "body": "what is my deductible"}
    return Tools(rt, be, load_routing("config")), rt, be


def test_f1_approval_cannot_be_used_on_another_email(tmp_path):
    tools, rt, be = make(tmp_path)
    d = tools.post_teams_approval(message_id="m1", draft="For Alex.", citations=CITE)["draft_id"]
    tok = rt.approvals.mint(draft_id=d, text="For Alex.", approver="a")
    with pytest.raises(ApprovalError, match="different email"):
        tools.send_reply(message_id="m9", to="other@example.com", draft_id=d, body="For Alex.", approval_token=tok)
    assert be.sent == []
    # the refused attempt did not spend the token
    tools.send_reply(message_id="m1", to="alex@example.com", draft_id=d, body="For Alex.", approval_token=tok)
    assert be.sent[0]["to"] == "alex@example.com"


def test_f1_unknown_draft_cannot_be_approved(tmp_path):
    _, rt, _ = make(tmp_path)
    with pytest.raises(ApprovalError, match="unknown draft"):
        rt.approvals.mint(draft_id="invented", text="x", approver="a")


@pytest.mark.parametrize("draft,cites", [
    ("Yes.", [{"doc": "made-up.pdf", "page": 99}]),
    ("Yes.", [{"doc": "Silver-PPO-SBC.pdf", "page": 7}]),
    ("Yes, a $5 copay.", CITE),
])
def test_f3_bad_citations_and_figures_never_reach_teams(tmp_path, draft, cites):
    tools, rt, be = make(tmp_path)
    with pytest.raises(DraftRejected):
        tools.post_teams_approval(message_id="m1", draft=draft, citations=cites)
    assert be.cards == {} and be.tags == {}
    assert '"result": "refused"' in open(rt.audit.path).read()


def test_f2_card_carries_the_email_safely_escaped(tmp_path):
    tools, _, be = make(tmp_path)
    nasty = 'Is PT covered?\n"}],"actions":[{"type":"Action.OpenUrl"'
    be.messages["m1"]["body"] = nasty
    tools.post_teams_approval(message_id="m1", draft='Say "yes".', citations=CITE)
    card = next(iter(be.cards.values()))
    assert card["sender"] == "alex@example.com" and card["subject"] == "PT coverage" and card["question"] == nasty
    for key in ("sender", "subject", "question", "draft"):
        assert json.loads(f'"{card[key + "_json"]}"') == card[key]


def test_f7_read_only_never_tags_the_mailbox_but_still_posts_the_card(tmp_path):
    tools, rt, be = make(tmp_path)
    rt.settings = Settings(read_only=True, audit_log_path=rt.settings.audit_log_path)
    r = tools.post_teams_approval(message_id="m1", draft="Yes, $30 copay.", citations=CITE)
    assert r["status"] == "awaiting_human_decision" and len(be.cards) == 1
    assert be.tags == {}


def test_f7_normal_mode_still_tags(tmp_path):
    tools, _, be = make(tmp_path)
    tools.post_teams_approval(message_id="m1", draft="Yes, $30 copay.", citations=CITE)
    assert be.tags == {"m1": "Triage: Benefits"}


def test_f7_read_only_tightened_live_stops_tagging(tmp_path):
    tools, rt, be = make(tmp_path)
    cfg = tmp_path / "s.yaml"
    cfg.write_text("read_only: true\n")
    rt.config_path = str(cfg)
    tools.post_teams_approval(message_id="m1", draft="Yes, $30 copay.", citations=CITE)
    assert be.tags == {}


def test_f2_flow_cards_show_sender_subject_and_question():
    flow = open("flows/approval_flow.json").read()
    for name in ("card_reply_approval", "card_supervisor"):
        card = open(f"flows/{name}.json").read()
        for key in ("sender_json", "subject_json", "question_json"):
            assert key in card and key in flow
