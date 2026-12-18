# send_reply

**What it does:** Send an approved reply from Outlook.

**Data it touches:** Sends one email as the shared mailbox.

**What it will never do:** Never sends without a valid single-use approval token (from `check_approval`) bound to the exact approved text and to the email the draft was written for. The token expires after `approval_ttl_seconds` (15 minutes by default). Never emails anyone but the sender of that email. Never sends for grievances. Never deletes mail. A wrong text, email or recipient is refused and audited; a wrong text or email does not use up the token, a wrong recipient does.

**Needs approval token:** yes | **Blocked in read-only mode:** yes

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
