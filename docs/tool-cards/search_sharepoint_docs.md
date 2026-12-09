# search_sharepoint_docs

**What it does:** Search SBC PDFs; returns doc, page, snippet.

**Data it touches:** One SharePoint library (Sites.Selected).

**What it will never do:** Never writes to SharePoint. Never answers when evidence is below threshold.

**Needs approval token:** no | **Blocked in read-only mode:** no

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
