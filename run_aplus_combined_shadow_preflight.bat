@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo ============================================================
echo APlus COMBINED SHADOW SUITE - READ-ONLY PREFLIGHT
echo No live scanner changes, no orders, no journal writes
echo ============================================================

echo [1/5] GEX calculator tests
"%PY%" -m unittest discover -s tests -p "test_gex_calculator.py" -v
if errorlevel 1 goto :failed

echo [2/5] 3-minute breakout shadow tests
"%PY%" -m unittest discover -s tests -p "test_breakout_breakdown_shadow.py" -v
if errorlevel 1 goto :failed

echo [3/5] Delta/Gamma flip tests
"%PY%" -m unittest discover -s research\delta-gamma-flip-shadow -p "test_delta_gamma_flip_shadow.py" -v
if errorlevel 1 goto :failed

echo [4/5] Ledger and snapshot audit tests
"%PY%" -m unittest discover -s research\delta-gamma-flip-shadow -p "test_shadow_data_audit.py" -v
if errorlevel 1 goto :failed

echo [5/5] Local ledger/snapshot preflight
"%PY%" research\delta-gamma-flip-shadow\shadow_data_audit.py --root "%CD%" --output data\reports\aplus_shadow_preflight.json
if errorlevel 1 goto :failed

echo.
echo PREFLIGHT COMPLETE. Review data\reports\aplus_shadow_preflight.json.
echo This is not a profitability report and does not authorize trading.
echo Optional historical 3m replay:
echo   "%PY%" run_three_minute_breakout_shadow_replay.py --days 28
exit /b 0

:failed
echo.
echo PREFLIGHT FAILED. Do not interpret results until the failing test/check is resolved.
exit /b 1
