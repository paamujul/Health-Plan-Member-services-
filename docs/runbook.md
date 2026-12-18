# Runbook

For whoever operates the triage server. Status: written from the code, not from a live deployment.

## Components and how to start them

| Component | Command | Needs |
|---|---|---|
| MCP server, local (Claude) | `uv run triage-mcp` | `TRIAGE_APPROVAL_SECRET` |
| MCP server, network | `uv run triage-mcp --http` (binds `127.0.0.1:8001`; `--host`, `--port`) | above, plus `MCP_API_KEY` (24+ characters) |
| REST facade and approval callback | `uv run uvicorn triage_mcp.rest:app` | `TRIAGE_APPROVAL_SECRET`, `GPT_API_KEY`, `FLOW_SHARED_KEY`, `PUBLIC_URL` |
| Daily report | `uv run triage-report` | see [daily-report.md](daily-report.md) |

The servers and the report must share one `state_db` file, so run them on the same host or volume.

Live Microsoft 365 mode: set `TRIAGE_BACKEND=graph` plus `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_CERT_PATH`,
`TEAMS_FLOW_URL` and `REPORTS_DRIVE_ID`. Without `TRIAGE_BACKEND=graph` it runs on sample data.

Put TLS in front of anything reachable from a network. The servers speak plain HTTP.

## Settings (`config/settings.yaml`)

| Key | Meaning |
|---|---|
| `kill_switch` | `true`: every tool refuses |
| `read_only` | `true` (default): no sending, no saving reports |
| `approval_ttl_seconds` | how long an approval token lives, 900 by default |
| `approvers` | emails allowed to approve a draft, as Teams reports the person who clicked. **Required with the Graph backend** (the server will not start without it). Empty is for the offline demo only. Restart to change; to stop one person at once, turn the kill switch on or revoke their access to the Teams channel |
| `grievance_check` | `false` (default). `true`: Claude re-reads each email the keyword rules call draftable and can only escalate it to a supervisor. Needs `ANTHROPIC_API_KEY`; the server will not start without it. Sends masked email text to Anthropic. Loosening this needs a restart; if the model is down, drafting and sending are refused until it is back (escalating to a supervisor still works) |
| `grievance_model` | model used for that check, `claude-sonnet-5-5` by default |
| `state_db`, `audit_log_path` | where approvals and the audit log are kept |
| `ops_site`, `audit_list_name` | SharePoint audit list; empty `ops_site` turns the mirror off |

## Plans (`config/plans.yaml`)

Lists each plan, its names and aliases, and the SBC files that belong to it. The server will not start without it.
- Every SBC file must be listed under exactly one plan. **A PDF that is not listed is never searched or cited.**
- The plan is found from a plan name or alias in the member's email. If none is named, or two are, nothing is drafted and the agent is told `needs_plan`. Add the aliases members actually use ("my silver plan").
- An alias or a file under two plans stops the server from starting.
- A file named here but missing from the library shows up as a `warnings` entry on search results.
- Changes need a restart.

## Turn it off

1. **Stop all tools now:** set `kill_switch: true` and save. Running servers notice on the next call, no restart.
2. **Also stop approvals:** the callback refuses too while the switch is on.
3. **Revoke access:** `infra/Revoke-Triage.ps1 -AppId <id>` removes the app's consent in Entra.
4. **Turn back on:** set `kill_switch: false` **and restart the servers.** A running server will not loosen itself.

A missing, unreadable or invalid settings file also makes every tool refuse. Fix the file; no restart needed
to recover from that case.

## Rotate secrets

| Secret | Effect of rotating | Steps |
|---|---|---|
| `TRIAGE_APPROVAL_SECRET` | Every outstanding approval token stops working | change it, restart; approvers must approve again |
| `MCP_API_KEY` | Network MCP clients lose access | change it, restart, update the clients |
| `GPT_API_KEY` | The Custom GPT loses access | change it, restart, update the GPT's action |
| `FLOW_SHARED_KEY` | The Power Automate flow's callbacks are refused | change it on the server and in the flow together |
| Flow trigger URL | Old URL stops working | regenerate in Power Automate, update `TEAMS_FLOW_URL` |
| App certificate | Graph calls fail | create a new one, upload to the app, update the path, restart |

Rotate all of them at once if a laptop, `.env` file or log with secrets may have leaked.

## Read the evidence

- **Audit log:** `logs/audit.jsonl`, one JSON entry per tool call: `timestamp`, `tool`, `result` (`ok`, `refused`,
  `error`), `approver`, masked `inputs`. Who approved what: filter `tool == "send_reply"`.
- **SharePoint list:** a copy of the same entries, if `ops_site` is set.
- **Dead letters:** `logs/audit.deadletter.jsonl` holds entries the SharePoint copy could not take. Each one is
  also in `audit.jsonl`. There is no replay tool yet; re-add them to the list by hand if an auditor needs them.
- **Approvals:** in `state_db`; use the `check_approval` tool rather than reading the file.

## Common problems

| Symptom | Likely cause | What to do |
|---|---|---|
| Server will not start, import error mentioning `FastMCP` | `mcp` 2.x installed | `uv sync`; the project pins `mcp<2` |
| `--http` exits at once | `MCP_API_KEY` missing or short | set a 24+ character key |
| Every tool says "kill switch is on" | switch is on, or the settings file is broken | check the file; see "Turn it off" |
| `send_reply` says token expired | more than 15 minutes since approval | approve again in Teams |
| `send_reply` says token is for a different email or already used | wrong `message_id`, or a retry | start from a new draft |
| Search says `needs_plan`, or a draft is refused with "plan is not clear" | the email names no plan, or two | ask the member; add the alias to `plans.yaml` if members use another name for the plan |
| A plan's searches find nothing and results carry `warnings` | a file named in `plans.yaml` is not in the SBC library (typo or not uploaded) | fix the name or upload the file |
| Callback answers 403 "bad decision key" | the flow is not sending `decision_key` from the trigger payload, or it is from another draft | check the flow's HTTP step against `approval_flow.json` |
| Callback answers 403 "approver is not on the approvers list" | the person is not in `approvers`, or Teams reports a different email than the one listed | add the address Teams shows; restart |
| Callback answers 409 | the draft was already approved or rejected (or two clicks raced) | start from a new draft if it was decided wrongly |
| Draft rejected: citation or figure | draft states something not on a cited page | fix the draft; do not loosen the check |
| Card never appears in Teams | `TEAMS_FLOW_URL` wrong, or the flow is off | check the flow run history |
| Approval never arrives | flow cannot reach the callback, or `FLOW_SHARED_KEY` differs | check the flow's HTTP step |
| No report saved | read-only mode, or kill switch | see [daily-report.md](daily-report.md) |

## If a wrong email was sent
1. Set `kill_switch: true`.
2. Find the send in `audit.jsonl`: time, `message_id`, `approver`.
3. Tell the plan's privacy officer. Whether this is a reportable breach is their decision, not the server's.
4. Keep the audit log and `state_db`; do not delete them.
5. Record how it happened. If the cause is one of the open findings in [threat-model.md](threat-model.md), update it.

## Backups and housekeeping
- Back up `state_db` and `logs/`. Nothing deletes them: set a retention period (see [hipaa-note.md](hipaa-note.md)).
- `.env` must be readable only by the service account (`chmod 600 .env`).
- Run `uv run pytest` after every upgrade.
