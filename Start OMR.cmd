@echo off
cd /d "%~dp0"
set "OMR_PYTHON=%~dp0runtime\python.exe"
if not exist "%OMR_PYTHON%" set "OMR_PYTHON=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%OMR_PYTHON%" set "OMR_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%OMR_PYTHON%" if exist "%~dp0OMR Runtime.cmd" call "%~dp0OMR Runtime.cmd"
if not exist "%OMR_PYTHON%" (
  if "%~1"=="" if exist "%~dp0Start OMR LAN.bat" (
    "%~dp0Start OMR LAN.bat"
  )
  echo Please run Setup OMR.cmd first.
  pause
  exit /b 1
)
set "OMR_DATA_DIR="
set "OMR_UPLOAD_DIR="
set "OMR_STORAGE_ROOT="
if not "%~1"=="" goto console
for %%I in ("%OMR_PYTHON%") do set "OMR_PYTHONW=%%~dpIpythonw.exe"
if exist "%OMR_PYTHONW%" (
  start "" "%OMR_PYTHONW%" -I -B "%~dp0scripts\desktop_launcher.py"
) else (
  start "" "%OMR_PYTHON%" -I -B "%~dp0scripts\desktop_launcher.py"
)
exit /b
:console
"%OMR_PYTHON%" -B scripts\run_omr.py %*
pause
