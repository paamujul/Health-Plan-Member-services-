<# .SYNOPSIS  Off switch #2: remove the app's consent. Pair with kill_switch: true in settings.yaml. #>
param([Parameter(Mandatory)][string]$AppId)
Connect-MgGraph -Scopes "Application.ReadWrite.All","AppRoleAssignment.ReadWrite.All"
$sp = Get-MgServicePrincipal -Filter "appId eq '$AppId'"
Get-MgServicePrincipalAppRoleAssignment -ServicePrincipalId $sp.Id | ForEach-Object {
  Remove-MgServicePrincipalAppRoleAssignment -ServicePrincipalId $sp.Id -AppRoleAssignmentId $_.Id
}
"Consent revoked for $AppId"
