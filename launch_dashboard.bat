@echo off
setlocal
cd /d "%~dp0"
title FinPilot Dashboard
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if not exist "dataset\requests.csv" (
  echo ERROR: dataset\requests.csv not found. Run START_FINPILOT.bat first.
  goto :failed
)
"%PY%" -c "import streamlit" >nul 2>nul
if errorlevel 1 (
  echo Installing the free Streamlit dashboard dependency...
  "%PY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :failed
)
"%PY%" -m streamlit run code\dashboard.py
if errorlevel 1 goto :failed
exit /b 0
:failed
echo.
echo Dashboard stopped because of an error. See the message above.
pause
exit /b 1
