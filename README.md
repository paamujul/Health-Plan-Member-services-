# Member Inquiry Triage Agent

MCP server (Python) that triages a health plan's shared inbox, drafts cited replies from SBC documents, and sends nothing until a human approves in Teams.

**Status:** v1.0. Runs fully offline in mock mode, and the code paths for Microsoft Graph, the Custom GPT REST facade and the audit-log mirror are tested against mocked HTTP.

**Not yet verified against a live tenant:** the Graph backend, the PowerShell scripts in `infra/`, the Power Automate flow in `flows/`, and the live model evals in `evals/`. Run those in a dev tenant with `-WhatIf` / test data first. Do not use real PHI with the Custom GPT unless your OpenAI agreement covers it.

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

Daily report: see [docs/daily-report.md](docs/daily-report.md).

Design: [architecture](docs/architecture.md) and [threat model](docs/threat-model.md). **No High findings are open, but nothing has been run in a real tenant: do not use with real member data yet.**
Operations: [runbook](docs/runbook.md), [HIPAA note](docs/hipaa-note.md), [tool cards](docs/tool-cards/).
