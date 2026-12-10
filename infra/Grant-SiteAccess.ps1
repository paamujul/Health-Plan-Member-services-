<#
.SYNOPSIS  Sites.Selected grants NOTHING until each site is granted explicitly. This grants the app one site.
.EXAMPLE   ./Grant-SiteAccess.ps1 -AppId <guid> -SiteUrl https://contoso.sharepoint.com/sites/MemberServices -Role read
.NOTES     Use -Role read for the SBC site, -Role write only for the site holding the audit list and reports.
           Prefer two separate sites so the app can never write where the plan documents live.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
  [Parameter(Mandatory)][string]$AppId,
  [Parameter(Mandatory)][string]$SiteUrl,
  [ValidateSet("read","write")][string]$Role = "read",
  [string]$AppName = "Member Triage Agent"
)
$ErrorActionPreference = "Stop"
Connect-MgGraph -Scopes "Sites.FullControl.All" -NoWelcome
$u = [Uri]$SiteUrl
$site = Get-MgSite -SiteId "$($u.Host):$($u.AbsolutePath)"
if ($PSCmdlet.ShouldProcess($SiteUrl, "Grant app $AppId '$Role'")) {
  Invoke-MgGraphRequest -Method POST -Uri "https://graph.microsoft.com/v1.0/sites/$($site.Id)/permissions" -Body (@{
    roles = @($Role); grantedToIdentities = @(@{ application = @{ id = $AppId; displayName = $AppName } })
  } | ConvertTo-Json -Depth 5) -ContentType "application/json" | Out-Null
  "Granted '$Role' on $SiteUrl to app $AppId."
}
