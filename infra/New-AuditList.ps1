<#
.SYNOPSIS  Create the SharePoint list that mirrors the JSONL audit log. Idempotent.
.NOTES     Columns match the audit entry fields. Restrict list permissions to compliance/internal audit,
           and remove "delete" for everyone so entries stay append-only.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
  [Parameter(Mandatory)][string]$SiteUrl,
  [string]$ListName = "Triage Audit Log"
)
$ErrorActionPreference = "Stop"
Connect-MgGraph -Scopes "Sites.Manage.All" -NoWelcome
$u = [Uri]$SiteUrl
$site = Get-MgSite -SiteId "$($u.Host):$($u.AbsolutePath)"
if (Get-MgSiteList -SiteId $site.Id -Filter "displayName eq '$ListName'") { "List '$ListName' already exists."; return }
$columns = @(
  @{ name = "Timestamp"; dateTime = @{ displayAs = "default"; format = "dateTime" } },
  @{ name = "User";      text = @{} },
  @{ name = "Tool";      text = @{} },
  @{ name = "Inputs";    text = @{ allowMultipleLines = $true } },   # PII already masked by the server
  @{ name = "Result";    text = @{} },
  @{ name = "Approver";  text = @{} },
  @{ name = "Detail";    text = @{ allowMultipleLines = $true } },
  @{ name = "EntryId";   text = @{} }
)
if ($PSCmdlet.ShouldProcess($SiteUrl, "Create list '$ListName'")) {
  $list = New-MgSiteList -SiteId $site.Id -BodyParameter @{ displayName = $ListName; columns = $columns; list = @{ template = "genericList" } }
  "Created list '$ListName' (id $($list.Id))."
}
