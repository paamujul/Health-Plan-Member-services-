<#
.SYNOPSIS  Create a PRIVATE Teams channel for approvers. Drafts can contain PHI, so keep membership tight.
.NOTES     Creating private channels needs delegated permission (a signed-in admin), not the app identity.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
  [Parameter(Mandatory)][string]$TeamId,
  [Parameter(Mandatory)][string]$OwnerUpn,
  [string]$ChannelName = "Member Triage Approvals"
)
$ErrorActionPreference = "Stop"
Connect-MgGraph -Scopes "Channel.Create","ChannelMember.ReadWrite.All" -NoWelcome
if (Get-MgTeamChannel -TeamId $TeamId -Filter "displayName eq '$ChannelName'") { "Channel '$ChannelName' already exists."; return }
$owner = Get-MgUser -UserId $OwnerUpn
if ($PSCmdlet.ShouldProcess($TeamId, "Create private channel '$ChannelName'")) {
  $ch = New-MgTeamChannel -TeamId $TeamId -BodyParameter @{
    displayName = $ChannelName; membershipType = "private"
    members = @(@{ "@odata.type" = "#microsoft.graph.aadUserConversationMember"; roles = @("owner")
                   "user@odata.bind" = "https://graph.microsoft.com/v1.0/users('$($owner.Id)')" })
  }
  "Created channel '$ChannelName'. TeamId=$TeamId ChannelId=$($ch.Id). Put both in the Power Automate flow parameters, then add approvers."
}
