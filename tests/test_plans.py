"""F5: a member's plan decides which documents can be searched and cited."""
from pathlib import Path

import pytest
import yaml

from triage_mcp.approval import ApprovalService
from triage_mcp.audit import AuditLog
from triage_mcp.backends import MockBackend
from triage_mcp.config import ConfigError, Settings, load_routing
from triage_mcp.drafter import DraftRejected
from triage_mcp.events import EventStore
from triage_mcp.guard import Runtime
from triage_mcp.plans import Plan, PlanCatalog, load_plans
from triage_mcp.policy import PolicyError
from triage_mcp.rag import Chunk, LocalRetriever
from triage_mcp.tools import Tools

SILVER = [{"doc": "Silver-PPO-SBC.pdf", "page": 2}]
GOLD = [{"doc": "Gold-HMO-SBC.pdf", "page": 2}]
ROOT = Path(__file__).resolve().parents[1]


def make(tmp_path):
    s = Settings(read_only=False, audit_log_path=str(tmp_path / "a.jsonl"))
    rt = Runtime(s, AuditLog(s.audit_log_path), ApprovalService("x" * 32), events=EventStore())
    be = MockBackend()
    be.messages["gold"] = {"id": "gold", "from": "gail@example.com", "subject": "PT",
                           "body": "Is physical therapy covered under my Gold HMO plan?"}
    be.messages["none"] = {"id": "none", "from": "nora@example.com", "subject": "PT",
                           "body": "Is physical therapy covered under my plan?"}
    be.messages["both"] = {"id": "both", "from": "bo@example.com", "subject": "PT",
                           "body": "I had the Silver PPO and now the Gold HMO. Is physical therapy covered?"}
    return Tools(rt, be, load_routing("config"), plans=load_plans("config")), rt, be


def gap_count(rt):
    return rt.events._db.execute("SELECT COUNT(*) FROM gaps").fetchone()[0]


# ---- the plan file
def test_the_shipped_plan_file_loads():
    assert load_plans("config").names() == ["Silver PPO", "Gold HMO"]


def test_alias_shared_by_two_plans_is_refused():
    with pytest.raises(ConfigError, match="alias"):
        PlanCatalog([Plan("a", "Alpha", ("shared",), frozenset({"a.pdf"})),
                     Plan("b", "Beta", ("shared",), frozenset({"b.pdf"}))])


def test_document_listed_under_two_plans_is_refused():
    with pytest.raises(ConfigError, match="both"):
        PlanCatalog([Plan("a", "Alpha", (), frozenset({"x.pdf"})), Plan("b", "Beta", (), frozenset({"x.pdf"}))])


def test_missing_or_malformed_plan_file_is_refused(tmp_path):
    with pytest.raises(ConfigError):
        load_plans(tmp_path)
    (tmp_path / "plans.yaml").write_text(yaml.dump({"plans": [{"id": "a", "name": "A", "documents": []}]}))
    with pytest.raises(ConfigError, match="no documents"):
        load_plans(tmp_path)
    (tmp_path / "plans.yaml").write_text("plans: nope")
    with pytest.raises(ConfigError):
        load_plans(tmp_path)


def test_resolve_by_name_alias_or_nothing():
    cat = load_plans("config")
    assert cat.resolve("Is PT covered on my SILVER   PPO?").id == "silver-ppo"
    assert cat.resolve("my gold plan").id == "gold-hmo"
    assert cat.resolve("Is PT covered on my plan?") is None
    assert cat.resolve("Silver PPO or Gold HMO, which is better?") is None  # two plans: not clear
    assert cat.resolve("my goldfish plan") is None  # whole words only


def test_one_plan_needs_no_name():
    assert PlanCatalog.everything().resolve("anything").id == "all"


# ---- search
def test_search_returns_only_the_members_plan(tmp_path):
    tools, _, _ = make(tmp_path)
    silver = tools.search_sharepoint_docs(query="physical therapy", message_id="m1")
    gold = tools.search_sharepoint_docs(query="physical therapy", message_id="gold")
    assert silver["plan"] == "Silver PPO" and {r["doc"] for r in silver["results"]} == {"Silver-PPO-SBC.pdf"}
    assert gold["plan"] == "Gold HMO" and {r["doc"] for r in gold["results"]} == {"Gold-HMO-SBC.pdf"}
    assert "$30" in silver["results"][0]["snippet"] and "$50" in gold["results"][0]["snippet"]


@pytest.mark.parametrize("message_id", ["none", "both"])
def test_unclear_plan_returns_nothing_and_says_why(tmp_path, message_id):
    tools, rt, _ = make(tmp_path)
    r = tools.search_sharepoint_docs(query="physical therapy", message_id=message_id)
    assert r["answerable"] is False and r["results"] == [] and r["needs_plan"] and r["plan"] is None
    assert r["plans"] == ["Silver PPO", "Gold HMO"]
    assert gap_count(rt) == 0  # not a hole in the documents, so it must not show up as one in the report


def test_the_plan_name_in_the_question_does_not_hurt_the_search(tmp_path):
    tools, _, _ = make(tmp_path)
    r = tools.search_sharepoint_docs(query="Is physical therapy covered under my Silver PPO plan?", message_id="m1")
    assert r["answerable"] and r["results"][0]["page"] == 2
    assert load_plans("config").without_plan_names("My Gold HMO deductible?") == "my deductible"


def test_a_caller_cannot_search_another_plan_for_an_email(tmp_path):
    tools, _, _ = make(tmp_path)
    with pytest.raises(PolicyError, match="silver-ppo"):
        tools.search_sharepoint_docs(query="physical therapy", message_id="m1", plan="gold-hmo")


def test_plan_argument_without_an_email(tmp_path):
    tools, _, _ = make(tmp_path)
    r = tools.search_sharepoint_docs(query="deductible", plan="gold-hmo")
    assert r["plan"] == "Gold HMO" and "$500" in r["results"][0]["snippet"]
    assert tools.search_sharepoint_docs(query="deductible")["needs_plan"] is True  # two plans, none named
    with pytest.raises(ValueError, match="unknown plan"):
        tools.search_sharepoint_docs(query="deductible", plan="platinum")


# ---- drafts and cards
def test_cannot_cite_another_plans_document(tmp_path):
    tools, _, be = make(tmp_path)
    # The Gold member's draft quotes the Silver SBC: the exact leak F5 describes.
    with pytest.raises(DraftRejected, match="not in retrieved evidence"):
        tools.post_teams_approval(message_id="gold", draft="Yes, $30 copay.", citations=SILVER)
    with pytest.raises(DraftRejected, match="not in retrieved evidence"):
        tools.post_teams_approval(message_id="m1", draft="Yes, $50 copay.", citations=GOLD)
    assert be.cards == {}


def test_right_plan_posts_and_the_card_names_it(tmp_path):
    tools, _, be = make(tmp_path)
    r = tools.post_teams_approval(message_id="gold", draft="Yes, $50 copay.", citations=GOLD)
    assert r["plan"] == "Gold HMO" and next(iter(be.cards.values()))["plan"] == "Gold HMO"
    # figures from the other plan are still not accepted on the right plan's citation
    with pytest.raises(DraftRejected, match="figures"):
        tools.post_teams_approval(message_id="gold", draft="Yes, $30 copay.", citations=GOLD)


@pytest.mark.parametrize("message_id", ["none", "both"])
def test_no_draft_when_the_plan_is_unclear_but_a_person_can_still_be_asked(tmp_path, message_id):
    tools, _, be = make(tmp_path)
    with pytest.raises(PolicyError, match="plan is not clear"):
        tools.post_teams_approval(message_id=message_id, draft="Yes, $30 copay.", citations=SILVER)
    assert be.cards == {} and be.tags == {}
    r = tools.post_teams_approval(message_id=message_id, draft="", citations=[], kind="supervisor_escalation")
    assert r["kind"] == "supervisor_escalation" and r["plan"] is None


def test_without_a_plan_file_everything_is_one_plan(tmp_path):
    tools, _, _ = make(tmp_path)
    tools.plans = PlanCatalog.everything()
    r = tools.search_sharepoint_docs(query="physical therapy", message_id="none")
    assert r["plan"] == "all documents" and {x["doc"] for x in r["results"]} == {"Silver-PPO-SBC.pdf", "Gold-HMO-SBC.pdf"}


def test_server_start_loads_the_plan_file(monkeypatch, tmp_path):
    from triage_mcp.runtime import build_tools
    monkeypatch.setenv("TRIAGE_APPROVAL_SECRET", "x" * 32)
    monkeypatch.setenv("TRIAGE_CONFIG", str(ROOT / "config" / "settings.yaml"))
    monkeypatch.chdir(tmp_path)  # relative paths in settings (logs/) then land in tmp
    tools, _ = build_tools()
    assert tools.plans.names() == ["Silver PPO", "Gold HMO"]
    monkeypatch.setenv("TRIAGE_CONFIG", str(tmp_path / "settings.yaml"))
    (tmp_path / "settings.yaml").write_text((ROOT / "config" / "settings.yaml").read_text())
    for name in ("routing.yaml", "categories.yaml"):
        (tmp_path / name).write_text((ROOT / "config" / name).read_text())
    with pytest.raises(ConfigError):  # no plans.yaml next to it: refuse to start rather than search everything
        build_tools()


# ---- scoring
CHUNKS = MockBackend().retriever


@pytest.mark.parametrize("question, page", [
    ("Is physical therapy covered?", 2),
    ("How many PT visits do I get?", 2),                              # abbreviation and plural
    ("What is my annual deductible?", 1),
    ("What's the most I could pay out of pocket in a year?", 1),
    ("what is the OOP max", 1),                                       # abbreviation
])
def test_questions_find_the_right_page(question, page):
    hit = CHUNKS.search(question, 0.25, docs={"Silver-PPO-SBC.pdf"})
    assert hit["answerable"] and hit["results"][0]["page"] == page


@pytest.mark.parametrize("question", [
    "Does my plan cover acupuncture?",
    "How much is the copay for a root canal?",   # shares only "copay" with the PT page
    "What is the weather today?",
    "",
])
def test_things_the_documents_never_mention_are_unanswerable(question):
    assert CHUNKS.search(question, 0.25)["answerable"] is False


def test_rare_words_outweigh_common_ones():
    r = LocalRetriever([Chunk("a.pdf", 1, "Chiropractic care is covered with a $20 copay per visit."),
                        Chunk("a.pdf", 2, "A $20 copay applies to office visits. Visits to specialists need a referral.")])
    assert r.search("chiropractic visits", 0.2)["results"][0]["page"] == 1


def test_document_filter_never_leaks_other_documents():
    both = CHUNKS.search("physical therapy copay visits", 0.0, top_k=10)["results"]
    assert {h["doc"] for h in both} == {"Silver-PPO-SBC.pdf", "Gold-HMO-SBC.pdf"}
    gold = CHUNKS.search("physical therapy copay visits", 0.0, top_k=10, docs={"Gold-HMO-SBC.pdf"})["results"]
    assert {h["doc"] for h in gold} == {"Gold-HMO-SBC.pdf"}
    assert CHUNKS.search("physical therapy", 0.0, docs=set())["results"] == []  # an empty set means nothing, not all


def test_a_listed_document_missing_from_the_library_is_reported(tmp_path):
    tools, _, _ = make(tmp_path)
    tools.plans = PlanCatalog([Plan("silver-ppo", "Silver PPO", (), frozenset({"Silver-PPO-SBC.pdf", "Typo-SBC.pdf"})),
                               Plan("gold-hmo", "Gold HMO", (), frozenset({"Gold-HMO-SBC.pdf"}))])
    r = tools.search_sharepoint_docs(query="deductible", message_id="m1")
    assert r["answerable"] and "Typo-SBC.pdf" in r["warnings"][0]
    assert "warnings" not in tools.search_sharepoint_docs(query="deductible", message_id="gold")
