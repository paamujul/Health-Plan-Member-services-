import json

import httpx

from triage_mcp.audit import AuditLog
from triage_mcp.audit_sink import MAX_TEXT, SharePointAuditSink, to_fields


def entry(i, **kw):
    return {"id": f"e{i}", "timestamp": "2026-12-09T00:00:00+00:00", "user": "agent", "tool": "send_reply",
            "inputs": {"to": "[EMAIL]"}, "result": "ok", "approver": "staff@plan.org", "detail": "", **kw}


class FakeGraph:
    def __init__(self, fail_first=0, always_fail=False, list_found=True):
        self.batches, self.fail_first, self.always_fail, self.list_found = [], fail_first, always_fail, list_found
        self.rows = []

    def __call__(self, method, url, **kw):
        if url.endswith("/sites/x.sharepoint.com:/sites/Ops"):
            return httpx.Response(200, json={"id": "S1"})
        if url.endswith("/sites/S1/lists"):
            return httpx.Response(200, json={"value": [{"id": "L1"}] if self.list_found else []})
        reqs = kw["json"]["requests"]
        self.batches.append(len(reqs))
        out = []
        for r in reqs:
            bad = self.always_fail or self.fail_first > 0
            if self.fail_first > 0:
                self.fail_first -= 1
            if not bad:
                self.rows.append(r["body"]["fields"])
            out.append({"id": r["id"], "status": 500 if bad else 201})
        return httpx.Response(200, json={"responses": out})


def sink(graph, tmp_path, **kw):
    return SharePointAuditSink(graph, "https://x.sharepoint.com/sites/Ops", "Triage Audit Log",
                               str(tmp_path / "dead.jsonl"), sleep=lambda s: None, **kw)


def test_batches_of_20(tmp_path):
    g = FakeGraph()
    sink(g, tmp_path, start=False)._send([entry(i) for i in range(20)])
    assert g.batches == [20] and len(g.rows) == 20 and g.rows[0]["EntryId"] == "e0"


def test_retries_only_failed_entries(tmp_path):
    g = FakeGraph(fail_first=2)
    sink(g, tmp_path, start=False)._send([entry(i) for i in range(5)])
    assert g.batches == [5, 2] and len(g.rows) == 5


def test_dead_letter_after_max_attempts(tmp_path):
    g = FakeGraph(always_fail=True)
    sink(g, tmp_path, start=False, max_attempts=3)._send([entry(1), entry(2)])
    lines = [json.loads(l) for l in open(tmp_path / "dead.jsonl")]
    assert [l["entry"]["id"] for l in lines] == ["e1", "e2"] and g.batches == [2, 2, 2]


def test_missing_list_dead_letters_not_raises(tmp_path):
    sink(FakeGraph(list_found=False), tmp_path, start=False, max_attempts=2)._send([entry(1)])
    assert open(tmp_path / "dead.jsonl").read()


def test_graph_outage_never_loses_entries_or_raises(tmp_path):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    sink(boom, tmp_path, start=False, max_attempts=2)._send([entry(1)])
    assert json.loads(open(tmp_path / "dead.jsonl").readline())["reason"] == "ConnectError"


def test_queue_full_goes_to_dead_letter(tmp_path):
    s = sink(FakeGraph(), tmp_path, start=False, max_queue=1)
    s(entry(1))
    s(entry(2))
    assert json.loads(open(tmp_path / "dead.jsonl").readline())["entry"]["id"] == "e2"


def test_long_text_truncated():
    f = to_fields(entry(1, detail="x" * 100000))
    assert len(f["Detail"]) < MAX_TEXT + 50 and f["Detail"].endswith("[truncated]")


def test_end_to_end_background_with_auditlog(tmp_path):
    g = FakeGraph()
    s = sink(g, tmp_path)
    log = AuditLog(str(tmp_path / "audit.jsonl"), [s])
    for i in range(25):
        log.record(user="agent", tool="get_email", inputs={"body": "call 555-123-4567"}, result="ok")
    s.flush()
    assert len(g.rows) == 25
    assert "555-123-4567" not in json.dumps(g.rows)
    assert len(open(tmp_path / "audit.jsonl").readlines()) == 25
