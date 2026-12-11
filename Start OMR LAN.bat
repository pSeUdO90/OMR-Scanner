@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1

if /i "%~1"=="--managed" goto :managed
if not "%~1"=="" if /i not "%~1"=="--check" (
    echo Usage: "%~nx0" [--check]
    exit /b 2
)

if not exist "backend\app\main.py" (
    echo Put this file in the OMR program folder, next to OMR.exe or Start OMR.cmd.
    goto :failed
)
if not exist "scripts\desktop_launcher.py" (
    echo This OMR installation is missing its desktop launcher files. Update or repair OMR first.
    goto :failed
)
if not exist "frontend\dist\index.html" (
    echo The OMR web build is missing. Use an installed copy of OMR or build the frontend first.
    goto :failed
)

set "OMR_PYTHON="
set "OMR_PY_ARGS="
set "OMR_PY_MODE=-I"
if exist "runtime\python.exe" set "OMR_PYTHON=%CD%\runtime\python.exe"
if not defined OMR_PYTHON if exist "backend\.venv\Scripts\python.exe" set "OMR_PYTHON=%CD%\backend\.venv\Scripts\python.exe"
if not defined OMR_PYTHON if exist ".venv\Scripts\python.exe" set "OMR_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined OMR_PYTHON (
    py -3.12 -E -B -c "import uvicorn, fastapi, cv2, pypdfium2" >nul 2>&1
    if not errorlevel 1 (
        set "OMR_PYTHON=py"
        set "OMR_PY_ARGS=-3.12"
        set "OMR_PY_MODE=-E"
    ) else (
        py -3.11 -E -B -c "import uvicorn, fastapi, cv2, pypdfium2" >nul 2>&1
        if not errorlevel 1 (
            set "OMR_PYTHON=py"
            set "OMR_PY_ARGS=-3.11"
            set "OMR_PY_MODE=-E"
        )
    )
)
if not defined OMR_PYTHON (
    echo OMR's Python runtime was not found. Run OMR Setup on this computer first.
    goto :failed
)

rem Use this installation's data pointer, never a data path inherited from the shell.
set "OMR_DATA_DIR="
set "OMR_UPLOAD_DIR="
set "OMR_STORAGE_ROOT="
set "OMR_ADMIN_PASSWORD="
set "PYTHONHOME="
set "PYTHONPATH="

rem Read the port independently so the batch also works with older launchers.
set "OMR_LAN_PORT="
for /f "delims=" %%P in ('powershell.exe -NoProfile -NonInteractive -Command "$path = Join-Path (Get-Location) 'OMR Port.txt'; if (-not (Test-Path -LiteralPath $path)) { 5175; exit }; $value = [IO.File]::ReadAllText($path).Trim(); $port = 0; if ($value -match '^[0-9]+$' -and [int]::TryParse($value, [ref]$port) -and $port -ge 1 -and $port -le 65535) { $port }"') do set "OMR_LAN_PORT=%%P"
if not defined OMR_LAN_PORT (
    echo OMR Port.txt must contain a port from 1 to 65535.
    goto :failed
)

set "OMR_INIT=import os, sys, uvicorn; from pathlib import Path; root=Path.cwd(); sys.path[:0]=[str(root/'backend'), str(root/'scripts')]; from desktop_launcher import configured_data_root; from app.machine_license import require_licensed_machine; data=configured_data_root(root); require_licensed_machine(root, force=True); print('OMR data folder: '+str(data), flush=True)"
if /i "%~1"=="--check" (
    "%OMR_PYTHON%" %OMR_PY_ARGS% %OMR_PY_MODE% -B -c "%OMR_INIT%"
    if errorlevel 1 exit /b 1
    echo OMR port: %OMR_LAN_PORT%
    exit /b 0
)

echo.
echo OMR LAN host. Keep this window open while the other PCs are using OMR.
echo On this PC: http://127.0.0.1:%OMR_LAN_PORT%
echo On the other PCs, use this PC's address on the same private network:
call :network
if errorlevel 1 goto :failed
echo Wait for Application startup complete before opening the link.
echo.

rem Check the port before relocating file paths or starting the application.
"%OMR_PYTHON%" %OMR_PY_ARGS% %OMR_PY_MODE% -B -c "import os, socket; probe=socket.socket(); probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1); probe.bind(('0.0.0.0',int(os.environ['OMR_LAN_PORT']))); probe.close()"
if errorlevel 1 (
    echo Could not open port %OMR_LAN_PORT%. Close an existing OMR host or other app using that port.
    goto :failed
)

"%OMR_PYTHON%" %OMR_PY_ARGS% %OMR_PY_MODE% -B -c "%OMR_INIT%; os.environ.update(OMR_STORAGE_ROOT=str(data)); from configure_data import relocate_on_start; relocate_on_start(data); uvicorn.run('app.main:app', host='0.0.0.0', port=int(os.environ['OMR_LAN_PORT']), access_log=False)"
if errorlevel 1 goto :failed
exit /b 0

:managed
rem Started by the desktop launcher after its normal licence and data checks.
if not defined OMR_LAN_PYTHON exit /b 2
if not defined OMR_LAN_PORT exit /b 2
call :network
if errorlevel 1 exit /b 1
"%OMR_LAN_PYTHON%" -I -B -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port "%OMR_LAN_PORT%" --no-access-log
exit /b

:network
powershell.exe -NoProfile -NonInteractive -Command "$ips = @(Get-NetConnectionProfile | Where-Object NetworkCategory -eq Private | ForEach-Object { Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue } | Where-Object { $_.IPAddress -notmatch '^(169\.254\.|127\.)' }); if ($ips.Count) { $ips | ForEach-Object { '  http://{0}:{1}  ({2})' -f $_.IPAddress, $env:OMR_LAN_PORT, $_.InterfaceAlias } } else { '  No active Private-network IPv4 address found. Check the Windows network profile.'; exit 1 }"
exit /b

:failed
if /i not "%~1"=="--check" pause
exit /b 1
