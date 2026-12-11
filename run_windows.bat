@echo off
setlocal
cd /d "%~dp0"
title FinPilot - Run Predictions
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
if not exist "dataset\requests.csv" (
  echo ERROR: dataset\requests.csv was not found. Run START_FINPILOT.bat first.
  goto :failed
)
"%PY%" -m unittest discover -s code\tests -v
if errorlevel 1 goto :failed
"%PY%" code\main.py --benchmark
if errorlevel 1 goto :failed
"%PY%" code\package_submission.py --root .
if errorlevel 1 goto :failed
echo.
echo Predictions and submission ZIP regenerated successfully.
pause
exit /b 0
:failed
echo.
echo Run failed. Review code\evaluation\evaluation_report.md and log.txt.
pause
exit /b 1
