@echo off
REM Double-click to start the Creator Asset Pipeline dashboard.
REM Uses cmd.exe, so PowerShell's "running scripts is disabled" (npm.ps1) message never appears.
cd /d "%~dp0"
REM Install any missing Python add-ons (for example the PDF reader) automatically, quietly, only when needed.
py -c "import PIL, google.genai, pypdf" >nul 2>nul || py -m pip install -r requirements.txt
call npm run desktop
if errorlevel 1 (
  echo.
  echo Something went wrong. Check that Node.js 20+ and Python 3.10+ are installed:
  echo     node --version      py --version
  pause
)
