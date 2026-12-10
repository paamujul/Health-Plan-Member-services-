<#
.SYNOPSIS  Create the Entra app with least-privilege Graph permissions. Run with -WhatIf first.
.NOTES     Requires: Install-Module Microsoft.Graph. Admin consent is a separate, human step.
#>
[CmdletBinding(SupportsShouldProcess)]
param([string]$Name = "Member Triage Agent")
Connect-MgGraph -Scopes "Application.ReadWrite.All"
$graph = Get-MgServicePrincipal -Filter "appId eq '00000003-0000-0000-c000-000000000000'"
$wanted = "Mail.ReadWrite","Mail.Send","Sites.Selected"  # narrowed afterwards: Set-MailboxScope.ps1 (one mailbox), Grant-SiteAccess.ps1 (named sites only)
$access = foreach ($w in $wanted) {
  $r = $graph.AppRoles | Where-Object { $_.Value -eq $w -and $_.AllowedMemberTypes -contains "Application" }
  @{ Id = $r.Id; Type = "Role" }
}
if ($PSCmdlet.ShouldProcess($Name, "Create app registration")) {
  $app = New-MgApplication -DisplayName $Name -RequiredResourceAccess @{ ResourceAppId = $graph.AppId; ResourceAccess = $access }
  "AppId: $($app.AppId). Add a certificate (not a secret) and store it in Key Vault. Grant admin consent manually."
}
