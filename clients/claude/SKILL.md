---
name: member-inquiry-triage
description: Triage a health plan's member services inbox, draft cited replies from SBC documents, and send them to Teams for human approval. Use when handling member emails.
---

# Member inquiry triage

Tools (MCP server `member-triage`): search_inbox, get_email, search_sharepoint_docs, post_teams_approval, send_reply, save_report_to_onedrive.

## Steps
1. `get_email` and read `triage.category`.
2. If `draft_allowed` is false (grievance/appeal/urgent): call `post_teams_approval` with `kind="supervisor_escalation"`. Write no draft. Stop.
3. Otherwise `search_sharepoint_docs` with `message_id` set to the email's id: the server finds the member's plan from the email and searches only that plan's documents. If `needs_plan` is true the plan is unclear: do not draft; ask the member which plan they have, or call `post_teams_approval` with `kind="supervisor_escalation"`. If `answerable` is false, say the documents don't cover it and escalate to staff. Do not guess. Cite only what this search returned.
4. Draft a short reply. Every claim must cite doc and page. Call `post_teams_approval`.
5. Stop. You cannot approve your own drafts. `send_reply` works only with a token a human creates in Teams; never invent one.

## Never
Give medical advice, promise coverage not in the documents, email anyone but the sender, or draft for a grievance.
