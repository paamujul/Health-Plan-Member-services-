# Member Inquiry Triage Agent

MCP server (Python) that triages a health plan's shared inbox, drafts cited replies from SBC documents, and sends nothing until a human approves in Teams.

**Status:** v1.0 scaffold. Runs fully offline in mock mode. The real Microsoft Graph backend (`TRIAGE_BACKEND=graph`), the REST facade for the Custom GPT, and the Power Automate flow are NOT built yet.

## Safety model
- `read_only: true` and `kill_switch: false` by default (`config/settings.yaml`).
- `send_reply` needs an HMAC approval token minted only by the server callback after a Teams click. It is single-use and bound to the draft id and exact text.
- Replies go only to the original sender. Grievances are never drafted or sent.
- Every call is logged to JSONL with PII masked.
- `post_teams_approval` works in read-only mode because it only asks a human; it sends nothing.

## Run
    python -m venv .venv && . .venv/bin/activate   # Python 3.10+
    pip install -e ".[dev]"
    pytest
    TRIAGE_APPROVAL_SECRET=$(openssl rand -hex 32) triage-mcp

See `docs/tool-cards/` and `infra/`.
