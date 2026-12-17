# Daily inbox report

`triage-report` builds yesterday's report (UTC) and saves it to `Reports/triage-YYYY-MM-DD.md` in OneDrive.

    uv run triage-report --dry-run                     # print only
    uv run triage-report --date 2026-12-16             # a specific day

## What it contains
| Section | Source | Note |
|---|---|---|
| Volume by category | inbox messages received that day, keyword triage | |
| Waiting on approval | drafts posted to Teams with no decision | status at the time the report runs |
| Grievances escalated | supervisor escalations, last 30 days | resolution is not tracked |
| Unanswered questions | document searches with no good match that day | PII-masked, but names are not detected |

Drafts and gaps are recorded from the day this feature is installed, in `state_db`. Run the report on the same
machine (or volume) as the MCP server, REST facade and callback so it sees the same file.

## Rules
- Saving needs `read_only: false`. In read-only mode the report is printed, not saved.
- `kill_switch: true` stops it before it reads any mail.
- The command reads the mailbox and writes one file. It sends no email.

## Schedule it
cron (machine clock in UTC), 06:00 daily:

    0 6 * * * cd /path/to/repo && set -a && . ./.env && set +a && uv run triage-report >> logs/report.log 2>&1

Keep `.env` readable only by the service account (`chmod 600 .env`).
