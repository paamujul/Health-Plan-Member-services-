# Tenant setup (PowerShell, Microsoft.Graph module)

**Status:** written but NOT run against a tenant. Run every script with `-WhatIf` first, in a dev tenant.
`Install-Module Microsoft.Graph, ExchangeOnlineManagement`

| # | Script | Needs | Does |
|---|---|---|---|
| 1 | `New-TriageApp.ps1` | App admin | Entra app, Graph permissions `Mail.ReadWrite`, `Mail.Send`, `Sites.Selected` |
| 2 | (manual) | Global/Privileged Role admin | Grant admin consent; add a certificate, store it in Key Vault |
| 3 | `Set-MailboxScope.ps1` | Exchange admin | Limit the app to ONE mailbox (without this, `Mail.*` reaches every mailbox) |
| 4 | `New-SbcLibrary.ps1` | Site owner | SBC document library |
| 5 | `New-AuditList.ps1` | Site owner | Audit list (not yet fed by the server) |
| 6 | `Grant-SiteAccess.ps1` | SharePoint admin | `read` on the SBC site, `write` only on the ops site |
| 7 | `New-TeamsChannel.ps1` | Signed-in team owner | Private approvals channel |
| - | `Revoke-Triage.ps1` | App admin | Off switch: removes consent. Pair with `kill_switch: true` |

Reports (`save_report_to_onedrive`) write to a drive on the ops site, so the app needs no tenant-wide file access.
