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
    decision_key: str = ""  # the per-draft secret the flow received in the card payload


def make_router(rt: Runtime) -> APIRouter:
    router = APIRouter()

    def refuse(d: Decision, status: int, why: str):
        rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                        result="refused", approver=d.approver, detail=why)
        raise HTTPException(status, why)

    @router.post("/approval/callback", include_in_schema=False)
    def callback(d: Decision, x_flow_key: str = Header("")):
        expected = os.environ.get("FLOW_SHARED_KEY", "")
        if not expected or not hmac.compare_digest(x_flow_key.encode(), expected.encode()):
            raise HTTPException(401, "bad flow key")
        settings = rt.effective()
        if settings.kill_switch:
            raise HTTPException(503, "kill switch on")
        # F4: the flow key is shared by every draft, so on its own it must not decide anything.
        try:
            rt.approvals.require_registered(d.draft_id)
        except ApprovalError as e:
            refuse(d, 404, str(e))
        try:
            rt.approvals.check_decision_key(d.draft_id, d.decision_key)
        except ApprovalError as e:
            refuse(d, 403, str(e))
        if settings.approvers and d.approver.strip().lower() not in settings.approvers:
            refuse(d, 403, "approver is not on the approvers list")
        if rt.approvals.is_decided(d.draft_id):
            refuse(d, 409, "this draft has already been decided")
        if d.decision == "reject":
            try:
                rt.approvals.record_decision(d.draft_id, "reject", d.approver, reason=d.reason)
            except ApprovalError as e:
                refuse(d, 409, str(e))
            rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                            result="rejected", approver=d.approver, detail=d.reason)
            return {"status": "rejected"}
        if d.decision not in ("approve", "edit") or not d.text:
            raise HTTPException(400, "approve/edit need the final text")
        token = rt.approvals.mint(draft_id=d.draft_id, text=d.text, approver=d.approver)
        try:
            rt.approvals.record_decision(d.draft_id, d.decision, d.approver, text=d.text, token=token)
        except ApprovalError as e:  # two callbacks raced: the first one wins, this token is never returned
            refuse(d, 409, str(e))
        rt.audit.record(user=rt.user, tool="teams_decision", inputs={"draft_id": d.draft_id},
                        result=d.decision, approver=d.approver)
        return {"approval_token": token}

    return router


_tools, _rt = build_tools()
app = FastAPI(title="triage approval callback")
app.include_router(make_router(_rt))
