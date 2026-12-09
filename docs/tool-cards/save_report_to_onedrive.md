# save_report_to_onedrive

**What it does:** Save the daily summary report.

**Data it touches:** Writes one Markdown file under Reports/.

**What it will never do:** Never overwrites other files. Disabled in read-only mode.

**Needs approval token:** no | **Blocked in read-only mode:** yes

**How to turn it off:**
1. Set `kill_switch: true` in `config/settings.yaml` (all tools refuse immediately).
2. Run `infra/Revoke-Triage.ps1 -AppId <id>` to remove the app's consent in Entra.

**Logging:** every call is written to `logs/audit.jsonl` with PII masked.
