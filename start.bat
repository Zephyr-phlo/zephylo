@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not defined ZEPHYLO_DOCLING_PYTHON if exist "..\.venv-docling\Scripts\python.exe" set "ZEPHYLO_DOCLING_PYTHON=%CD%\..\.venv-docling\Scripts\python.exe"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv
  if errorlevel 1 exit /b 1
)
.venv\Scripts\python.exe -m pip install -e .
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m playwright install chromium
if errorlevel 1 exit /b 1
echo Starting Zephylo Studio...
.venv\Scripts\zephylo.exe serve %*
