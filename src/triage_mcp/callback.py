"""HTTPS endpoint called by the Power Automate flow after a human clicks a Teams card button.
The flow authenticates with a shared key header; the approver identity comes from Teams."""
from __future__ import annotations

import hmac
import os

from fastapi import APIRouter, FastAPI, Header, HTTPException
from pydantic import BaseModel

from .approval import ApprovalError
from .guard import Runtime
from .runtime import build_tools


class Decision(BaseModel):
    draft_id: str
    decision: str  # approve | edit | reject
    approver: str
    text: str = ""
    reason: str = ""


def make_router(rt: Runtime) -> APIRouter:
    router = APIRouter()

    @router.post("/approval/callback", include_in_schema=False)
    def callback(d: Decision, x_flow_key: str = Header("")):
        expected = os.environ.get("FLOW_SHARED_KEY", "")
        if not expected or not hmac.compare_digest(x_flow_key.encode(), expected.encode()):
            raise HTTPException(401, "bad flow key")
        if rt.effective().kill_switch:
            raise HTTPException(503, "kill switch on")
        if d.decision == "reject":
            rt.approvals.record_decision(d.draft_id, "reject", d.approver, reason=d.reason)
            rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                            result="rejected", approver=d.approver, detail=d.reason)
            return {"status": "rejected"}
        if d.decision not in ("approve", "edit") or not d.text:
            raise HTTPException(400, "approve/edit need the final text")
        try:
            token = rt.approvals.mint(draft_id=d.draft_id, text=d.text, approver=d.approver)
        except ApprovalError as e:
            rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                            result="refused", approver=d.approver, detail=str(e))
            raise HTTPException(404, str(e)) from e
        rt.approvals.record_decision(d.draft_id, d.decision, d.approver, text=d.text, token=token)
        rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                        result=d.decision, approver=d.approver)
        return {"approval_token": token}

    return router


_tools, _rt = build_tools()
app = FastAPI(title="triage approval callback")
app.include_router(make_router(_rt))
