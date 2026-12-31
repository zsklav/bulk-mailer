@echo off
cd /d "%~dp0"
python -m venv .venv
if errorlevel 1 goto error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
echo Setup complete. Open start_ui.bat to launch Bulk Mailer.
pause
exit /b 0
:error
echo Setup failed. Install Python 3.11 or newer and enable Add Python to PATH, then try again.
pause
exit /b 1
