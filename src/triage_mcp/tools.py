"""The six MCP tools. Everything goes through guarded()."""
from __future__ import annotations

import json
import uuid

from .approval import text_hash
from .backends import Backend
from .classifier import classify
from .config import Routing
from .drafter import verify_citations
from .escalation import CheckUnavailable
from .guard import Runtime, guarded
from .plans import PlanCatalog
from .policy import PolicyError, check_draftable, check_reply_recipient


class Tools:
    def __init__(self, rt: Runtime, backend: Backend, routing: Routing, checker=None, plans=None):
        self.rt, self.backend, self.routing, self.checker = rt, backend, routing, checker
        # build_tools() always passes the real catalog. Without one (tests, demos) every document is one plan.
        self.plans = plans or PlanCatalog.everything()

    def _plan_for(self, m: dict):
        """The plan the member's email names, or None when it cannot be told (see plans.py)."""
        return self.plans.resolve(f"{m['subject']} {m['body']}")

    def _triage(self, m: dict, check: bool = True) -> dict:
        """Keyword rules first, then (if enabled) Claude's second check. The second check can only make the
        result stricter: it never runs on an email the rules already escalated, and it cannot loosen one.
        `second_check` is off | ok | escalated | unavailable | not_run."""
        t = classify(f"{m['subject']} {m['body']}", self.routing)
        t["second_check"] = "off"
        if not t["draft_allowed"] or self.checker is None:
            return t
        events = self.rt.events
        verdict = events.get_escalation(m["id"]) if events else None
        if verdict is None:
            if not check:
                t["second_check"] = "not_run"
                return t
            try:
                verdict = self.checker.check(m["subject"], m["body"])
            except CheckUnavailable:
                # Cannot tell whether this is a grievance, so nothing may be drafted. Not remembered: retry later.
                t.update(draft_allowed=False, second_check="unavailable")
                return t
            if events:
                events.record_escalation(m["id"], verdict["grievance"], verdict["reason"])
        t["second_check"] = "ok"
        if verdict["grievance"]:
            category = (self.routing.supervisor_escalation or self.routing.no_draft_categories)[0]
            t.update(category=category, draft_allowed=False, escalate_to_supervisor=True,
                     outlook_tag=self.routing.outlook_tags.get(category),
                     reason=f"second check: {verdict['reason']}", second_check="escalated")
        return t

    @guarded("search_inbox")
    def search_inbox(self, query: str, top: int = 10) -> list:
        top = max(1, min(top, 50))
        return [{"id": m["id"], "from": m["from"], "subject": m["subject"]}
                for m in self.backend.list_messages(query, top)]

    @guarded("get_email")
    def get_email(self, message_id: str) -> dict:
        m = self.backend.get_message(message_id)
        return {**m, "triage": self._triage(m)}

    @guarded("search_sharepoint_docs")
    def search_sharepoint_docs(self, query: str, message_id: str = "", plan: str = "") -> dict:
        """Search the SBCs of ONE plan. Pass message_id for a member's email: the server then decides the plan
        from that email and a `plan` argument must agree with it. Without message_id, `plan` (an id from
        config/plans.yaml) is required unless there is only one plan."""
        if message_id:
            chosen = self._plan_for(self.backend.get_message(message_id))
            if plan and chosen and plan != chosen.id:
                raise PolicyError(f"email is about plan {chosen.id}, not {plan}")
        else:
            chosen = self.plans.get(plan) if plan else (self.plans.plans[0] if len(self.plans.plans) == 1 else None)
            if plan and chosen is None:
                raise ValueError(f"unknown plan {plan!r}; known: {[p.id for p in self.plans.plans]}")
        if chosen is None:
            return {"answerable": False, "results": [], "plan": None, "needs_plan": True,
                    "message": "The member's plan is not clear from the email. Do not draft. Ask the member which "
                               "plan they have or escalate to a supervisor.", "plans": self.plans.names()}
        result = self.backend.retriever.search(self.plans.without_plan_names(query),
                                               self.rt.settings.min_retrieval_score, docs=chosen.documents)
        if not result["answerable"] and self.rt.events:
            self.rt.events.record_gap(query)
        out = {**result, "plan": chosen.name}
        missing = sorted(chosen.documents - {c.doc for c in self.backend.retriever.chunks}) if chosen.documents else []
        if missing:  # a typo in plans.yaml or a PDF not uploaded: say so rather than look like "not covered"
            out["warnings"] = [f"documents listed for this plan are not in the SBC library: {missing}"]
        return out

    @guarded("post_teams_approval")
    def post_teams_approval(self, message_id: str, draft: str, citations: list,
                            kind: str = "reply_approval") -> dict:
        """Posts a review card. Allowed in read-only mode: it asks a human, it changes nothing."""
        m = self.backend.get_message(message_id)
        triage = self._triage(m)
        if triage["second_check"] == "unavailable" and kind != "supervisor_escalation":
            raise PolicyError("grievance check unavailable; cannot post a draft, try again later")
        if kind == "supervisor_escalation":
            draft = ""
            citations = []
        elif not triage["draft_allowed"]:
            kind, draft, citations = "supervisor_escalation", "", []
        elif not citations:
            raise ValueError("a draft needs at least one citation (doc and page)")
        plan = None
        if kind != "supervisor_escalation":
            # F5: the plan comes from the email, never from the caller, and only its documents may be cited.
            plan = self._plan_for(m)
            if plan is None:
                raise PolicyError("the member's plan is not clear from the email; ask the member or escalate to a "
                                  "supervisor")
            passages = [{"doc": c.doc, "page": c.page, "snippet": c.text}
                        for c in self.backend.retriever.chunks_for(plan.documents)]
            verify_citations(draft, citations, passages)
        draft_id = str(uuid.uuid4())
        if kind != "supervisor_escalation":
            self.rt.approvals.register(draft_id, message_id)
        # What the approver needs to judge the draft. The *_json copies are escaped so that email
        # text cannot break out of, or inject elements into, the card JSON the flow assembles.
        shown = {"sender": m["from"], "subject": m["subject"][:200], "question": m["body"][:1500], "draft": draft}
        card_id = self.backend.post_card({
            "kind": kind, "draft_id": draft_id, "message_id": message_id,
            "citations": citations, "plan": plan.name if plan else "", "draft_hash": text_hash(draft), **shown,
            # For the flow only (never returned to the AI client): it must echo this back when it reports the
            # human's decision. Escalations are not decided through the callback, so they carry none.
            **({} if kind == "supervisor_escalation" else {"decision_key": self.rt.approvals.decision_key(draft_id)}),
            **{f"{k}_json": json.dumps(v)[1:-1] for k, v in shown.items()}})
        if self.rt.events:
            self.rt.events.record_draft(draft_id, message_id, kind, triage["category"])
        # Tagging changes the mailbox, so it follows read-only mode. The card itself only asks a human.
        if triage["outlook_tag"] and not self.rt.effective().read_only:
            self.backend.tag_message(message_id, triage["outlook_tag"])
        return {"card_id": card_id, "draft_id": draft_id, "kind": kind, "plan": plan.name if plan else None,
                "status": "awaiting_human_decision"}

    @guarded("check_approval")
    def check_approval(self, draft_id: str) -> dict:
        """Read-only: has a human decided yet? The token inside is bound to the exact approved text."""
        return self.rt.approvals.get_decision(draft_id)

    @guarded("send_reply", writes=True, needs_token=True)
    def send_reply(self, message_id: str, to: str, draft_id: str, body: str) -> dict:
        m = self.backend.get_message(message_id)
        check_reply_recipient(m["from"], to)
        triage = self._triage(m)
        if triage["second_check"] == "unavailable":
            raise PolicyError("grievance check unavailable; will not send, try again later")
        check_draftable(triage["category"], self.routing.no_draft_categories)
        self.backend.send_mail(message_id, to, body)
        return {"sent": True}

    @guarded("save_report_to_onedrive", writes=True)
    def save_report_to_onedrive(self, date: str, content: str) -> dict:
        return {"path": self.backend.save_file(f"Reports/triage-{date}.md", content)}
