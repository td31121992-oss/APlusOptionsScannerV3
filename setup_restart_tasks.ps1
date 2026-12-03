# Run ONCE from an elevated (Administrator) PowerShell:   powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_restart_tasks.ps1
# Creates two on-demand tasks (no schedule) that the dashboard's restart buttons run. Safe to re-run.
param([string]$ProjectRoot = "C:\Users\Aplus\Desktop\APlusOptionsScannerV3")
$ErrorActionPreference = "Stop"
$user = "$env:USERDOMAIN\$env:USERNAME"
function Register-Restart([string]$Name, [string]$Script, [string]$Level) {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ProjectRoot\$Script`"" -WorkingDirectory $ProjectRoot
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel $Level
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $Name -Action $action -Principal $principal -Settings $settings -Force | Out-Null
    Write-Host "Created $Name ($Level)" -ForegroundColor Green
}
Register-Restart "APlus_Restart_Scanner" "restart_scanner_task.ps1" "Highest"
Register-Restart "APlus_Restart_Dashboard" "restart_dashboard_task.ps1" "Limited"
