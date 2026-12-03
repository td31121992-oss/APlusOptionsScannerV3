# Run by the scheduled task APlus_Restart_Scanner (elevated; see setup_restart_tasks.ps1). Same restart as restart_scanner_elevated.ps1, with the candle-refresh shadow switched on as in the manual restarts.
param([string]$ProjectRoot = "C:\Users\Aplus\Desktop\APlusOptionsScannerV3")
$env:INTRADAY_CANDLE_REFRESH = "SHADOW"
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectRoot "restart_scanner_elevated.ps1") -ProjectRoot $ProjectRoot
