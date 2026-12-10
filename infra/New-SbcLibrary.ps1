<#
.SYNOPSIS  Create the SharePoint document library that holds the plan SBC PDFs. Idempotent.
.EXAMPLE   ./New-SbcLibrary.ps1 -SiteUrl https://contoso.sharepoint.com/sites/MemberServices -WhatIf
#>
[CmdletBinding(SupportsShouldProcess)]
param(
  [Parameter(Mandatory)][string]$SiteUrl,
  [string]$LibraryName = "SBC Documents"   # must match sbc_library in config/settings.yaml
)
$ErrorActionPreference = "Stop"
Connect-MgGraph -Scopes "Sites.Manage.All" -NoWelcome
$u = [Uri]$SiteUrl
$site = Get-MgSite -SiteId "$($u.Host):$($u.AbsolutePath)"
$existing = Get-MgSiteList -SiteId $site.Id -Filter "displayName eq '$LibraryName'"
if ($existing) { "Library '$LibraryName' already exists (id $($existing.Id)). Nothing to do."; return }
if ($PSCmdlet.ShouldProcess("$SiteUrl", "Create document library '$LibraryName'")) {
  $lib = New-MgSiteList -SiteId $site.Id -BodyParameter @{ displayName = $LibraryName; list = @{ template = "documentLibrary" } }
  "Created library '$LibraryName' (id $($lib.Id)). Upload SBC PDFs, then restrict who can edit it."
}
