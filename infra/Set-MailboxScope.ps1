<#
.SYNOPSIS  Restrict the app to ONE mailbox. Without this, Mail.* reaches every mailbox in the tenant.
#>
param([Parameter(Mandatory)][string]$AppId, [Parameter(Mandatory)][string]$Mailbox)
Connect-ExchangeOnline
New-ServicePrincipal -AppId $AppId -ObjectId $AppId -DisplayName "Member Triage Agent" -ErrorAction SilentlyContinue
New-ManagementScope -Name "TriageMailboxOnly" -RecipientRestrictionFilter "PrimarySmtpAddress -eq '$Mailbox'"
New-ManagementRoleAssignment -App $AppId -Role "Application Mail.ReadWrite" -CustomResourceScope "TriageMailboxOnly"
New-ManagementRoleAssignment -App $AppId -Role "Application Mail.Send" -CustomResourceScope "TriageMailboxOnly"
