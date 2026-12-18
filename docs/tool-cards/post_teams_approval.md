# post_teams_approval

**What it does:** Post a draft to Teams for Approve/Edit/Reject; tags the email in Outlook.

**Data it touches:** The draft, its citations, and the member's sender, subject and first 1,500 characters of the message, which it posts through Power Automate to one private Teams channel. Writes the draft and its email id to `state_db`. Sets an Outlook category on the email.

**What it will never do:** Never sends email. Never posts a draft for a grievance; those go to a supervisor with no draft. Never posts a draft whose citation is not on a retrieved page, or whose figures (dollar amounts, visit counts, percentages) are not on a cited page; it refuses and audits it.

**Known issue:** it still sets the Outlook category in read-only mode (finding F7 in the threat model).

**Needs approval token:** no | **Blocked in read-only mode:** no

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
