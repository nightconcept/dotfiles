#Requires -RunAsAdministrator
# Let LAN and tailnet devices reach celes' T3 Code server (docs/windows-desktop.md, "T3 Code").
# Windows' "allow this app?" prompt left Block rules for t3.exe on the Public profile, and a Block
# rule beats any Allow, so remove those and allow the server's port from the LAN only. Tailnet
# devices arrive through Rinoa's subnet route with a 192.168.1.x address. Safe to run again.
param([int]$Port = 3773, [string]$RemoteAddress = '192.168.1.0/24')

$name = "T3 Code (LAN, TCP $Port)"
Get-NetFirewallRule -Direction Inbound -Action Block -ErrorAction SilentlyContinue |
    Where-Object { ($_ | Get-NetFirewallApplicationFilter).Program -like '*\.t3\runtime\versions\*\t3.exe' } |
    ForEach-Object { Write-Host "Removing block rule: $($_.DisplayName)"; $_ | Remove-NetFirewallRule }

Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP `
    -LocalPort $Port -RemoteAddress $RemoteAddress -Profile Any | Out-Null
Write-Host "Allowed inbound TCP $Port from $RemoteAddress."
