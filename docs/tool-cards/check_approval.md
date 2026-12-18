# check_approval

**What it does:** Reports whether a staff member has approved or rejected a draft posted to Teams. When approved, it returns the final text and the single-use approval token that `send_reply` needs.

**Data it touches:** Reads one row of the approvals table in `state_db`: status, approver, final text, token. No mailbox, no Microsoft 365 call.

**What it will never do:** Never creates or changes an approval; only the Teams callback can. Never returns a token for a draft nobody approved. The token it returns works only for the exact approved text, on the email the draft was written for, once, within `approval_ttl_seconds` (15 minutes by default).

**Needs approval token:** no | **Blocked in read-only mode:** no

**Returns:** `{"status": "pending"}`, `{"status": "rejected", "approver", "reason"}`, or `{"status": "approved", "approver", "text", "approval_token"}`.

**Handle with care:** the token authorises one send. Treat it like a credential. Never log or show it to anyone but the next `send_reply` call.

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml`; it takes effect on the next call, no restart.
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl`.
