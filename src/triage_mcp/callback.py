"""HTTPS endpoint called by the Power Automate flow after a human clicks a Teams card button.
The flow authenticates with a shared key header; the approver identity comes from Teams."""
from __future__ import annotations

import hmac
import os

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from .runtime import build_tools

app = FastAPI(title="triage approval callback")
_tools, _rt = build_tools()


class Decision(BaseModel):
    draft_id: str
    decision: str  # approve | edit | reject
    approver: str
    text: str = ""
    reason: str = ""


@app.post("/approval/callback")
def callback(d: Decision, x_flow_key: str = Header("")):
    if not hmac.compare_digest(x_flow_key, os.environ.get("FLOW_SHARED_KEY", "\0")):
        raise HTTPException(401, "bad flow key")
    if _rt.settings.kill_switch:
        raise HTTPException(503, "kill switch on")
    if d.decision == "reject":
        _rt.audit.record(user=_rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                         result="rejected", approver=d.approver, detail=d.reason)
        return {"status": "rejected"}
    if d.decision not in ("approve", "edit") or not d.text:
        raise HTTPException(400, "approve/edit need the final text")
    token = _rt.approvals.mint(draft_id=d.draft_id, text=d.text, approver=d.approver)
    _rt.audit.record(user=_rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                     result=d.decision, approver=d.approver)
    return {"approval_token": token}
