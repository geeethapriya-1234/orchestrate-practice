@echo off
setlocal
cd /d "%~dp0"
title FinPilot - Project Setup and Run
cls
echo ================================================================
echo  FINPILOT - PROFESSIONAL PROJECT SETUP, PUBLISH AND RUN
echo  Destination: geeethapriya-1234/orchestrate-practice
echo ================================================================
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python was not found in PATH.
  echo Install Python 3.11 or newer, select Add Python to PATH, then retry.
  goto :failed
)
python -u scripts\publish_and_run.py
if errorlevel 1 goto :failed
echo.
echo The setup finished. The dashboard runs in its own window.
echo Your project folder is shown above.
echo.
pause
exit /b 0
:failed
echo.
echo SETUP DID NOT COMPLETE. Read the error above and publish_run.log.
echo This window will remain open so you can see the error.
echo.
pause
exit /b 1
