@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv
  if errorlevel 1 exit /b 1
)
.venv\Scripts\python.exe -m pip install -e .
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m playwright install chromium
if errorlevel 1 exit /b 1
echo Local: http://127.0.0.1:8792
echo LAN: start.bat --host 0.0.0.0 ^(use your LAN IP on a trusted network^)
.venv\Scripts\zephylo.exe serve %*
