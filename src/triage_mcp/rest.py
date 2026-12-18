"""REST facade for the Custom GPT Action. Same tool functions as the MCP server, so the
guards, approval rules and audit log apply identically. Also hosts the Teams callback so one
deployment serves both."""
from __future__ import annotations

import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .approval import ApprovalError
from .callback import make_router
from .guard import ToolRefused
from .policy import PolicyError
from .runtime import build_tools

_tools, _rt = build_tools()

app = FastAPI(
    title="Member Inquiry Triage",
    version="1.1.1",
    description="Triage member emails and draft cited replies. Nothing is sent without human approval in Teams.",
    servers=[{"url": os.environ.get("PUBLIC_URL", "https://YOUR-HOST")}],
    docs_url=None, redoc_url=None,
)


def require_key(authorization: str = Header("")):
    """GPT Actions send the key as 'Authorization: Bearer <key>' (API key auth type: Bearer)."""
    expected = os.environ.get("GPT_API_KEY", "")
    given = authorization.removeprefix("Bearer ").strip()
    if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(401, "invalid API key")


auth = [Depends(require_key)]


@app.exception_handler(ToolRefused)
@app.exception_handler(ApprovalError)
@app.exception_handler(PolicyError)
async def _refused(request, exc):
    return JSONResponse(status_code=403, content={"refused": str(exc)})


@app.exception_handler(KeyError)
async def _missing(request, exc):
    return JSONResponse(status_code=404, content={"error": "not found"})


@app.exception_handler(ValueError)
async def _invalid(request, exc):
    return JSONResponse(status_code=422, content={"error": str(exc)})


class Citation(BaseModel):
    doc: str
    page: int


class ApprovalRequest(BaseModel):
    message_id: str
    draft: str = Field("", description="Reply text. Leave empty for supervisor_escalation.")
    citations: list[Citation] = []
    kind: str = Field("reply_approval", description="reply_approval or supervisor_escalation")


class ReplyRequest(BaseModel):
    message_id: str
    to: str = Field(description="Must be the original sender")
    draft_id: str
    body: str = Field(description="Exactly the text a human approved")
    approval_token: str = Field(description="From check_approval. Never invent one.")


class ReportRequest(BaseModel):
    date: str
    content: str


@app.get("/emails", operation_id="searchInbox", dependencies=auth,
         summary="Search the member services inbox")
def search_inbox(query: str, top: int = Query(10, ge=1, le=50)):
    return _tools.search_inbox(query=query, top=top)


@app.get("/emails/{message_id}", operation_id="getEmail", dependencies=auth,
         summary="Get one email with its triage category; draft_allowed=false means escalate, do not draft")
def get_email(message_id: str):
    return _tools.get_email(message_id=message_id)


@app.get("/documents/search", operation_id="searchPlanDocuments", dependencies=auth,
         summary="Search the member's plan SBC documents; pass message_id; needs_plan=true means do not draft")
def search_docs(query: str, message_id: str = "", plan: str = ""):
    return _tools.search_sharepoint_docs(query=query, message_id=message_id, plan=plan)


@app.post("/approvals", operation_id="requestApproval", dependencies=auth,
          summary="Post a draft to Teams for human approval. Sends nothing.")
def request_approval(r: ApprovalRequest):
    return _tools.post_teams_approval(message_id=r.message_id, draft=r.draft,
                                      citations=[c.model_dump() for c in r.citations], kind=r.kind)


@app.get("/approvals/{draft_id}", operation_id="checkApproval", dependencies=auth,
         summary="Check whether a human has approved or rejected a draft")
def check_approval(draft_id: str):
    return _tools.check_approval(draft_id=draft_id)


@app.post("/replies", operation_id="sendApprovedReply", dependencies=auth,
          summary="Send a human-approved reply to the original sender")
def send_reply(r: ReplyRequest):
    return _tools.send_reply(**r.model_dump())


@app.post("/reports", operation_id="saveDailyReport", dependencies=auth,
          summary="Save the daily summary report")
def save_report(r: ReportRequest):
    return _tools.save_report_to_onedrive(date=r.date, content=r.content)


app.include_router(make_router(_rt))
