"""The six MCP tools. Everything goes through guarded()."""
from __future__ import annotations

import json
import uuid

from .approval import text_hash
from .backends import Backend
from .classifier import classify
from .config import Routing
from .drafter import verify_citations
from .guard import Runtime, guarded
from .policy import check_draftable, check_reply_recipient


class Tools:
    def __init__(self, rt: Runtime, backend: Backend, routing: Routing):
        self.rt, self.backend, self.routing = rt, backend, routing

    @guarded("search_inbox")
    def search_inbox(self, query: str, top: int = 10) -> list:
        top = max(1, min(top, 50))
        return [{"id": m["id"], "from": m["from"], "subject": m["subject"]}
                for m in self.backend.list_messages(query, top)]

    @guarded("get_email")
    def get_email(self, message_id: str) -> dict:
        m = self.backend.get_message(message_id)
        return {**m, "triage": classify(f"{m['subject']} {m['body']}", self.routing)}

    @guarded("search_sharepoint_docs")
    def search_sharepoint_docs(self, query: str) -> dict:
        result = self.backend.retriever.search(query, self.rt.settings.min_retrieval_score)
        if not result["answerable"] and self.rt.events:
            self.rt.events.record_gap(query)
        return result

    @guarded("post_teams_approval")
    def post_teams_approval(self, message_id: str, draft: str, citations: list,
                            kind: str = "reply_approval") -> dict:
        """Posts a review card. Allowed in read-only mode: it asks a human, it changes nothing."""
        m = self.backend.get_message(message_id)
        triage = classify(f"{m['subject']} {m['body']}", self.routing)
        if kind == "supervisor_escalation":
            draft = ""
            citations = []
        elif not triage["draft_allowed"]:
            kind, draft, citations = "supervisor_escalation", "", []
        elif not citations:
            raise ValueError("a draft needs at least one citation (doc and page)")
        if kind != "supervisor_escalation":
            passages = [{"doc": c.doc, "page": c.page, "snippet": c.text} for c in self.backend.retriever.chunks]
            verify_citations(draft, citations, passages)
        draft_id = str(uuid.uuid4())
        if kind != "supervisor_escalation":
            self.rt.approvals.register(draft_id, message_id)
        # What the approver needs to judge the draft. The *_json copies are escaped so that email
        # text cannot break out of, or inject elements into, the card JSON the flow assembles.
        shown = {"sender": m["from"], "subject": m["subject"][:200], "question": m["body"][:1500], "draft": draft}
        card_id = self.backend.post_card({
            "kind": kind, "draft_id": draft_id, "message_id": message_id,
            "citations": citations, "draft_hash": text_hash(draft), **shown,
            **{f"{k}_json": json.dumps(v)[1:-1] for k, v in shown.items()}})
        if self.rt.events:
            self.rt.events.record_draft(draft_id, message_id, kind, triage["category"])
        # Tagging changes the mailbox, so it follows read-only mode. The card itself only asks a human.
        if triage["outlook_tag"] and not self.rt.effective().read_only:
            self.backend.tag_message(message_id, triage["outlook_tag"])
        return {"card_id": card_id, "draft_id": draft_id, "kind": kind,
                "status": "awaiting_human_decision"}

    @guarded("check_approval")
    def check_approval(self, draft_id: str) -> dict:
        """Read-only: has a human decided yet? The token inside is bound to the exact approved text."""
        return self.rt.approvals.get_decision(draft_id)

    @guarded("send_reply", writes=True, needs_token=True)
    def send_reply(self, message_id: str, to: str, draft_id: str, body: str) -> dict:
        m = self.backend.get_message(message_id)
        check_reply_recipient(m["from"], to)
        cat = classify(f"{m['subject']} {m['body']}", self.routing)["category"]
        check_draftable(cat, self.routing.no_draft_categories)
        self.backend.send_mail(message_id, to, body)
        return {"sent": True}

    @guarded("save_report_to_onedrive", writes=True)
    def save_report_to_onedrive(self, date: str, content: str) -> dict:
        return {"path": self.backend.save_file(f"Reports/triage-{date}.md", content)}
