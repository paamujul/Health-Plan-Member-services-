import httpx
import pytest

from triage_mcp.config import Settings
from triage_mcp.graph_backend import GraphBackend, GraphError, chunks_from_pages


class Cred:
    def get_token(self, scope):
        class T: token = "t"
        return T()


def backend(handler, **kw):
    s = Settings(mailbox="ms@plan.org", sharepoint_site="https://x.sharepoint.com/sites/MS", sbc_library="SBC")
    return GraphBackend(s, Cred(), client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_get_message_maps_fields_and_requests_text_body():
    seen = {}
    def h(req):
        seen["url"], seen["prefer"] = str(req.url), req.headers["Prefer"]
        return httpx.Response(200, json={"id": "AAA=", "subject": "s", "from": {"emailAddress": {"address": "a@b.com"}},
                                         "body": {"content": "hello"}})
    m = backend(h).get_message("AAA=")
    assert m == {"id": "AAA=", "subject": "s", "from": "a@b.com", "body": "hello"}
    assert "/users/ms@plan.org/messages/AAA%3D" in seen["url"] and "text" in seen["prefer"]


def test_message_id_injection_rejected():
    with pytest.raises(GraphError):
        backend(lambda r: httpx.Response(200)).get_message("../../users/other")


def test_error_does_not_leak_body():
    b = backend(lambda r: httpx.Response(403, text="patient John Doe SSN 123-45-6789"))
    with pytest.raises(GraphError) as e:
        b.get_message("abc")
    assert "John" not in str(e.value)


def test_retries_on_429(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = []
    def h(req):
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "0"}) if len(calls) < 3 else httpx.Response(200, json={"value": []})
    assert backend(h).list_messages("pt", 5) == [] and len(calls) == 3


def test_reply_and_tag_endpoints():
    reqs = []
    b = backend(lambda r: (reqs.append((r.method, r.url.path)), httpx.Response(202))[1])
    b.send_mail("abc", "a@b.com", "hi")
    b.tag_message("abc", "Triage: Benefits")
    assert reqs == [("POST", "/v1.0/users/ms@plan.org/messages/abc/reply"), ("PATCH", "/v1.0/users/ms@plan.org/messages/abc")]


def test_save_file_restricted_to_reports():
    b = backend(lambda r: httpx.Response(200), reports_drive_id="d1")
    assert b.save_file("Reports/x.md", "c") == "Reports/x.md"
    for bad in ("../x.md", "/etc/x", "Other/x.md"):
        with pytest.raises(GraphError):
            b.save_file(bad, "c")


def test_post_card_requires_https_flow():
    b = backend(lambda r: httpx.Response(200), teams_flow_url="http://insecure")
    with pytest.raises(GraphError):
        b.post_card({"draft_id": "d"})


def test_chunks_keep_page_numbers():
    cs = chunks_from_pages("a.pdf", ["page one text", "", "page three " * 100], max_chars=100)
    assert cs[0].page == 1 and {c.page for c in cs} == {1, 3}
