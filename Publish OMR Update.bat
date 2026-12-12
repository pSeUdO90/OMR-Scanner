@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1

if not defined OMR_RELEASE_PYTHON if exist "E:\Codex\2026-11-28\c\work\omr-test-venv\Scripts\python.exe" set "OMR_RELEASE_PYTHON=E:\Codex\2026-11-28\c\work\omr-test-venv\Scripts\python.exe"
if not defined OMR_RELEASE_PYTHON if exist "backend\.venv\Scripts\python.exe" set "OMR_RELEASE_PYTHON=%CD%\backend\.venv\Scripts\python.exe"
if not defined OMR_RELEASE_PYTHON goto :python_launcher

"%OMR_RELEASE_PYTHON%" -B "%~dp0scripts\publish_omr_update.py" %*
goto :finished

:python_launcher
py -3.12 -B "%~dp0scripts\publish_omr_update.py" %*

:finished
set "OMR_RELEASE_EXIT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %OMR_RELEASE_EXIT%
