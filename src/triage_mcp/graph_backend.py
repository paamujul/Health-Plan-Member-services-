"""Microsoft Graph backend (app-only, certificate auth).

Mailbox scope is enforced by Exchange RBAC (infra/Set-MailboxScope.ps1); this class
additionally only ever addresses the single configured mailbox/site.
Teams cards go through a Power Automate flow (TEAMS_FLOW_URL), which also receives the button clicks."""
from __future__ import annotations

import io
import re
import time
import uuid
from urllib.parse import quote, urlparse

import httpx

from .config import Settings
from .rag import Chunk, LocalRetriever

GRAPH = "https://graph.microsoft.com/v1.0"
_ID = re.compile(r"^[A-Za-z0-9_\-=+.]+$")


class GraphError(Exception):
    pass


def _check_id(value: str) -> str:
    if not _ID.match(value or ""):
        raise GraphError("invalid message id")
    return quote(value, safe="")


def chunks_from_pages(doc: str, pages: list[str], max_chars: int = 700) -> list[Chunk]:
    """Split page text into chunks, keeping 1-based page numbers for citations."""
    out = []
    for n, text in enumerate(pages, start=1):
        text = " ".join(text.split())
        for i in range(0, len(text), max_chars):
            piece = text[i:i + max_chars].strip()
            if piece:
                out.append(Chunk(doc, n, piece))
    return out


class GraphBackend:
    def __init__(self, settings: Settings, credential, *, teams_flow_url: str = "",
                 reports_drive_id: str = "", client: httpx.Client | None = None):
        self.s = settings
        self.cred = credential
        self.teams_flow_url = teams_flow_url
        self.reports_drive_id = reports_drive_id
        self.http = client or httpx.Client(timeout=30)
        self._retriever: LocalRetriever | None = None
        self._mb = quote(settings.mailbox, safe="@.")

    # ---- plumbing
    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        for attempt in range(4):
            token = self.cred.get_token("https://graph.microsoft.com/.default").token
            headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
            r = self.http.request(method, url, headers=headers, **kw)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(min(float(r.headers.get("Retry-After", 2 ** attempt)), 30))
                continue
            if r.status_code >= 400:
                raise GraphError(f"Graph {method} failed: {r.status_code}")  # no body: may hold PHI
            return r
        raise GraphError("Graph retries exhausted")

    def request(self, method: str, url: str, **kw) -> httpx.Response:
        """Authenticated, retrying Graph call (used by the audit sink)."""
        return self._request(method, url, **kw)

    # ---- mail
    def list_messages(self, query: str, top: int) -> list[dict]:
        q = query.replace('"', " ").strip()
        r = self._request("GET", f"{GRAPH}/users/{self._mb}/mailFolders/inbox/messages",
                          params={"$search": f'"{q}"', "$top": top, "$select": "id,subject,from"})
        return [{"id": m["id"], "subject": m.get("subject", ""),
                 "from": m["from"]["emailAddress"]["address"], "body": ""} for m in r.json()["value"]]

    def list_received(self, start: str, end: str) -> list[dict]:
        """Every inbox message received in [start, end), with the full text body so triage sees all of it."""
        url = f"{GRAPH}/users/{self._mb}/mailFolders/inbox/messages"
        params = {"$filter": f"receivedDateTime ge {start} and receivedDateTime lt {end}",
                  "$top": 100, "$select": "id,subject,body"}
        out: list[dict] = []
        while url:
            data = self._request("GET", url, params=params,
                                 headers={"Prefer": 'outlook.body-content-type="text"'}).json()
            out += [{"id": m["id"], "subject": m.get("subject", ""), "body": m["body"]["content"]}
                    for m in data["value"]]
            url, params = data.get("@odata.nextLink"), None
            if url and not url.startswith(GRAPH + "/"):
                raise GraphError("unexpected paging link")  # never send the token elsewhere
        return out

    def get_message(self, message_id: str) -> dict:
        mid = _check_id(message_id)
        r = self._request("GET", f"{GRAPH}/users/{self._mb}/messages/{mid}",
                          params={"$select": "id,subject,from,body"},
                          headers={"Prefer": 'outlook.body-content-type="text"'})
        m = r.json()
        return {"id": m["id"], "subject": m.get("subject", ""),
                "from": m["from"]["emailAddress"]["address"], "body": m["body"]["content"]}

    def tag_message(self, message_id: str, tag: str) -> None:
        mid = _check_id(message_id)
        self._request("PATCH", f"{GRAPH}/users/{self._mb}/messages/{mid}", json={"categories": [tag]})

    def send_mail(self, message_id: str, to: str, body: str) -> None:
        mid = _check_id(message_id)
        # /reply goes to the original sender by construction; policy.py already verified `to`.
        self._request("POST", f"{GRAPH}/users/{self._mb}/messages/{mid}/reply", json={"comment": body})

    # ---- teams (via Power Automate)
    def post_card(self, card: dict) -> str:
        if not self.teams_flow_url:
            raise GraphError("TEAMS_FLOW_URL is not configured")
        if urlparse(self.teams_flow_url).scheme != "https":
            raise GraphError("TEAMS_FLOW_URL must be https")
        r = self.http.post(self.teams_flow_url, json=card)
        if r.status_code >= 400:
            raise GraphError(f"Teams flow failed: {r.status_code}")
        return card.get("draft_id") or str(uuid.uuid4())

    # ---- files
    def save_file(self, path: str, content: str) -> str:
        if not self.reports_drive_id:
            raise GraphError("REPORTS_DRIVE_ID is not configured")
        if ".." in path or path.startswith("/") or not path.startswith("Reports/"):
            raise GraphError("reports may only be written under Reports/")
        self._request("PUT", f"{GRAPH}/drives/{quote(self.reports_drive_id, safe='')}/root:/{quote(path)}:/content",
                      content=content.encode("utf-8"), headers={"Content-Type": "text/markdown"})
        return path

    # ---- SBC documents
    @property
    def retriever(self) -> LocalRetriever:
        if self._retriever is None:
            self._retriever = LocalRetriever(self._load_sbc_chunks())
        return self._retriever

    def _load_sbc_chunks(self) -> list[Chunk]:
        from pypdf import PdfReader
        u = urlparse(self.s.sharepoint_site)
        site = self._request("GET", f"{GRAPH}/sites/{u.netloc}:{u.path}").json()["id"]
        drives = self._request("GET", f"{GRAPH}/sites/{site}/drives").json()["value"]
        drive = next((d for d in drives if d["name"] == self.s.sbc_library), None)
        if not drive:
            raise GraphError("SBC library not found")
        items = self._request("GET", f"{GRAPH}/drives/{drive['id']}/root/children",
                              params={"$top": 200}).json()["value"]
        chunks: list[Chunk] = []
        for it in items:
            if not it["name"].lower().endswith(".pdf"):
                continue
            data = self._request("GET", f"{GRAPH}/drives/{drive['id']}/items/{it['id']}/content",
                                 follow_redirects=True).content
            pages = [p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages]
            chunks += chunks_from_pages(it["name"], pages)
        return chunks
