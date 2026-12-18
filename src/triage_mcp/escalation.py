"""Second check for grievances, run by Claude after the keyword rules.

It can only make triage stricter. The rules run first and are never overridden: an email they call a
grievance never reaches the model. If the model says grievance, the email is routed to a supervisor
with no draft. If it says anything else, or fails, nothing is loosened."""
from __future__ import annotations

from pathlib import Path

from .pii import mask_text

PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "grievance_check.md"
MODEL = "claude-sonnet-5-5"
MAX_CHARS = 4000

CHECK_TOOL = {
    "name": "report_grievance_check",
    "description": "Report whether this email must go to a human supervisor.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"grievance": {"type": "boolean"}, "reason": {"type": "string"}},
        "required": ["grievance", "reason"],
        "additionalProperties": False,
    },
}


class CheckUnavailable(Exception):
    """The model could not be reached or did not answer. Callers must fail closed, never open."""


class GrievanceChecker:
    def __init__(self, client=None, model: str = MODEL):
        if client is None:
            import anthropic
            client = anthropic.Anthropic()  # raises at startup if no API key: better than failing open later
        self.client, self.model = client, model

    def check(self, subject: str, body: str) -> dict:
        """Returns {"grievance": bool, "reason": str}. Raises CheckUnavailable on any failure."""
        text = mask_text(f"Subject: {subject}\n\n{body}")[:MAX_CHARS]
        try:
            r = self.client.messages.create(
                model=self.model, max_tokens=4096, system=PROMPT_PATH.read_text(),
                tools=[CHECK_TOOL], tool_choice={"type": "auto"}, output_config={"effort": "low"},
                messages=[{"role": "user", "content": f"<member_email>\n{text}\n</member_email>"}])
        except Exception as e:
            raise CheckUnavailable(type(e).__name__) from e
        for block in r.content:
            if block.type == "tool_use" and block.name == CHECK_TOOL["name"]:
                out = block.input
                if not isinstance(out.get("grievance"), bool):
                    raise CheckUnavailable("malformed answer")
                reason = " ".join(mask_text(str(out.get("reason", ""))).split())[:120]
                return {"grievance": out["grievance"], "reason": reason}
        raise CheckUnavailable(f"no answer (stop_reason={getattr(r, 'stop_reason', '?')})")
