# Run by the scheduled task APlus_Restart_Dashboard (see setup_restart_tasks.ps1): stop the dashboard listening on its port, start it again.
param([string]$ProjectRoot = "C:\Users\Aplus\Desktop\APlusOptionsScannerV3", [int]$Port = 8765)
Start-Sleep -Seconds 3                                   # let the page that asked receive its answer
$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($conn) { Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
Start-Process -FilePath "pythonw" -ArgumentList "aplus_live_pnl_dashboard.py" -WorkingDirectory $ProjectRoot
