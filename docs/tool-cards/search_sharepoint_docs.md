# search_sharepoint_docs

**What it does:** Search the SBC PDFs of one plan; returns doc, page, snippet. Pass `message_id`: the server finds the member's plan from the email (by plan name or alias in `config/plans.yaml`) and searches only that plan's documents. If the plan is unclear it returns `needs_plan: true` and no results. `plan` (an id) can be given instead of `message_id` for staff searches, and must agree with the email when both are given. Words are matched after stemming (visits = visit) and weighted by how rare they are in the documents.

**Data it touches:** One SharePoint library (Sites.Selected).

**What it will never do:** Never writes to SharePoint. Never answers when evidence is below threshold. Never returns a page from a document that is not listed under the member's plan. Never searches everything when the plan is unclear. Limit: the plan is what the member says in the email, not an enrollment check.

**Needs approval token:** no | **Blocked in read-only mode:** no

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
