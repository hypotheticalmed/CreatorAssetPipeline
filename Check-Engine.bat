@echo off
REM Double-click to check the engine: version, doctor, models Google offers your key, offline selftest.
cd /d "%~dp0"
py run_cap.py version
echo.
py run_cap.py doctor
echo.
py run_cap.py models --probe
echo.
py run_cap.py selftest
echo.
pause
