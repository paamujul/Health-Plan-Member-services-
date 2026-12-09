# send_reply

**What it does:** Send an approved reply from Outlook.

**Data it touches:** Sends one email as the shared mailbox.

**What it will never do:** Never sends without a valid single-use approval token bound to the exact text. Never emails anyone but the original sender. Never sends for grievances. Never deletes mail.

**Needs approval token:** yes | **Blocked in read-only mode:** yes

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
