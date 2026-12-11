@echo off
cd /d "%~dp0"
py -3.12 -m venv backend\.venv
if errorlevel 1 (
  echo Install Python 3.12 first, then run this setup again.
  pause
  exit /b 1
)
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if errorlevel 1 exit /b 1
backend\.venv\Scripts\python.exe scripts\configure_data.py
pause
