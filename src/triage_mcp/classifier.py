"""Rule-based triage. Rules run before any LLM, so grievance language can never be missed by a model."""
from __future__ import annotations

from .config import Routing


def classify(text: str, routing: Routing) -> dict:
    low = text.lower()
    for rule in routing.rules:
        for kw in rule["keywords"]:
            if kw in low:
                return _result(rule["category"], routing, f"matched '{kw.strip()}'")
    return _result(routing.default_category, routing, "default")


def _result(category: str, routing: Routing, why: str) -> dict:
    return {
        "category": category,
        "reason": why,
        "draft_allowed": category not in routing.no_draft_categories,
        "escalate_to_supervisor": category in routing.supervisor_escalation,
        "outlook_tag": routing.outlook_tags.get(category),
    }
