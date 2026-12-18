"""Draft cited replies with Claude, then verify the draft before a human ever sees it.

The model is not trusted: every citation must come from the retrieved evidence, and every
number in the reply must appear in the evidence. Failing drafts are rejected, not sent to Teams."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from .pii import mask_text
from .policy import PolicyError, check_draftable

PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "draft_reply.md"
MODEL = "claude-sonnet-5-5"

SUBMIT_DRAFT_TOOL = {
    "name": "submit_draft",
    "description": "Submit the drafted reply with its citations.",
    "strict": True,  # input always matches the schema; required now that tool use cannot be forced
    "input_schema": {
        "type": "object",
        "properties": {
            "cannot_answer": {"type": "boolean"},
            "reply": {"type": "string"},
            "citations": {"type": "array", "items": {
                "type": "object", "properties": {"doc": {"type": "string"}, "page": {"type": "integer"}},
                "required": ["doc", "page"], "additionalProperties": False}},
        },
        "required": ["cannot_answer", "reply", "citations"],
        "additionalProperties": False,
    },
}


class LLM(Protocol):
    def draft(self, system: str, user: str) -> dict: ...


class ClaudeLLM:
    def __init__(self, client=None, model: str = MODEL):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client, self.model = client, model

    def draft(self, system: str, user: str) -> dict:
        # Sonnet 5.5 rejects temperature/top_p/top_k and forced tool_choice (400), and it thinks by default,
        # so max_tokens must leave room for thinking. The prompt tells the model to call submit_draft; if it
        # answers in plain text instead (or refuses), there is no draft and we reject rather than guess.
        r = self.client.messages.create(
            model=self.model, max_tokens=4096, system=system,
            tools=[SUBMIT_DRAFT_TOOL], tool_choice={"type": "auto"},
            output_config={"effort": "medium"},
            messages=[{"role": "user", "content": user}])
        for block in r.content:
            if block.type == "tool_use" and block.name == "submit_draft":
                return block.input
        raise DraftRejected(f"model did not return a draft (stop_reason={r.stop_reason})")


class DraftRejected(PolicyError):
    """A PolicyError so the guard audits it as refused and REST returns 403."""


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def build_user_message(email_body: str, evidence: list[dict], mask_pii: bool = True) -> str:
    body = mask_text(email_body) if mask_pii else email_body
    ev = "\n".join(f'<passage doc="{e["doc"]}" page="{e["page"]}">{e["snippet"]}</passage>' for e in evidence)
    return f"<evidence>\n{ev}\n</evidence>\n\n<member_email>\n{body}\n</member_email>"


def draft_reply(llm: LLM, *, triage: dict, email_body: str, evidence: dict,
                no_draft_categories: tuple = ("complaint_grievance",), mask_pii: bool = True) -> dict:
    """Returns {"status": "drafted", reply, citations} or {"status": "no_answer"}.
    Raises PolicyError for grievances and DraftRejected for drafts that fail verification."""
    check_draftable(triage["category"], no_draft_categories)
    if not evidence.get("answerable") or not evidence.get("results"):
        return {"status": "no_answer", "reason": "documents do not cover this question"}

    results = evidence["results"]
    raw = llm.draft(PROMPT_PATH.read_text(), build_user_message(email_body, results, mask_pii))

    if raw.get("cannot_answer"):
        return {"status": "no_answer", "reason": "model found no supporting evidence"}
    reply, cites = (raw.get("reply") or "").strip(), raw.get("citations") or []
    if not reply or not cites:
        raise DraftRejected("draft has no text or no citations")
    verify_citations(reply, cites, results)
    return {"status": "drafted", "reply": reply,
            "citations": [{"doc": c["doc"], "page": c["page"]} for c in cites]}


def verify_citations(reply: str, cites: list, passages: list[dict]) -> None:
    """Every citation must be a real passage, and every number in the reply must appear in a cited one."""
    allowed = {(p["doc"], p["page"]) for p in passages}
    bad = [c for c in cites if (c.get("doc"), c.get("page")) not in allowed]
    if bad:
        raise DraftRejected(f"citation not in retrieved evidence: {bad[0]}")
    wanted = {(c["doc"], c["page"]) for c in cites}
    supported = _numbers(" ".join(p["snippet"] for p in passages if (p["doc"], p["page"]) in wanted))
    # numbers that are just page references like "page 2" are allowed
    supported |= {str(c["page"]) for c in cites}
    unsupported = _numbers(reply) - supported
    if unsupported:
        raise DraftRejected(f"reply states figures not in the cited evidence: {sorted(unsupported)}")
