# search_inbox

**What it does:** Search the member services mailbox by keyword.

**Data it touches:** Mail metadata (sender, subject) from one mailbox.

**What it will never do:** Never deletes, moves or edits mail. Never reads another mailbox.

**Needs approval token:** no | **Blocked in read-only mode:** no

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
