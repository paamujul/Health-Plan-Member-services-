"""MCP server (stdio by default, streamable HTTP with --http)."""
from __future__ import annotations

import sys

from mcp.server.fastmcp import FastMCP

from .runtime import build_tools

mcp = FastMCP("member-triage")
_tools, _rt = build_tools()


@mcp.tool()
def search_inbox(query: str, top: int = 10) -> list:
    """Search the member services mailbox. Read-only."""
    return _tools.search_inbox(query=query, top=top)


@mcp.tool()
def get_email(message_id: str) -> dict:
    """Get one email plus its triage category. Grievances have draft_allowed=false."""
    return _tools.get_email(message_id=message_id)


@mcp.tool()
def search_sharepoint_docs(query: str, message_id: str = "", plan: str = "") -> dict:
    """Search the SBC documents of the member's plan. Always pass message_id of the email you are answering:
    the server finds the plan from it. Returns doc, page and snippet, or answerable=false. needs_plan=true
    means the plan is unclear: do not draft, ask the member or escalate."""
    return _tools.search_sharepoint_docs(query=query, message_id=message_id, plan=plan)


@mcp.tool()
def post_teams_approval(message_id: str, draft: str, citations: list, kind: str = "reply_approval") -> dict:
    """Post a draft to Teams for a human to approve, edit or reject. Sends nothing."""
    return _tools.post_teams_approval(message_id=message_id, draft=draft, citations=citations, kind=kind)


@mcp.tool()
def check_approval(draft_id: str) -> dict:
    """Has a human approved this draft in Teams? Returns status, final text and the approval token."""
    return _tools.check_approval(draft_id=draft_id)


@mcp.tool()
def send_reply(message_id: str, to: str, draft_id: str, body: str, approval_token: str) -> dict:
    """Send an approved reply. Needs the approval token issued by the Teams card."""
    return _tools.send_reply(message_id=message_id, to=to, draft_id=draft_id, body=body,
                             approval_token=approval_token)


@mcp.tool()
def save_report_to_onedrive(date: str, content: str) -> dict:
    """Save the daily report. Disabled in read-only mode."""
    return _tools.save_report_to_onedrive(date=date, content=content)


def _arg(name: str, default: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> None:
    if "--http" not in sys.argv:
        mcp.run(transport="stdio")
        return
    # Network transport: refuse to start unauthenticated, and bind to localhost unless told otherwise.
    import uvicorn

    from .http_auth import BearerAuthMiddleware, load_key
    app = BearerAuthMiddleware(mcp.streamable_http_app(), load_key())
    uvicorn.run(app, host=_arg("--host", "127.0.0.1"), port=int(_arg("--port", "8001")))


if __name__ == "__main__":
    main()
