@echo off
REM PASO local founder build: the real app on this computer with saved local data.
REM No cloud, no production database, no paid AI. Close this window to stop.
REM   paso_local.bat                 start PASO and open the browser
REM   paso_local.bat --smoke-test    run the automatic browser check of every page
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  echo The Python environment "venv" is missing. Create it first:
  echo   python -m venv venv
  echo   venv\Scripts\pip install -r requirements-dev.txt
  pause
  exit /b 1
)
if not exist .offline_lab\local\.setup_done (
  echo First run: one-time setup, needs internet ...
  venv\Scripts\python.exe scripts\setup_local.py || (echo Setup failed. & pause & exit /b 1)
)
if "%1"=="--smoke-test" (
  venv\Scripts\python.exe scripts\founder_smoke_test.py
  pause
  exit /b
)
venv\Scripts\python.exe scripts\paso_local.py %*
if errorlevel 1 pause
