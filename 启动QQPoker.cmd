@echo off
setlocal
cd /d "%~dp0"
title QQPoker - Local Table
if not exist ".venv\Scripts\python.exe" (
    uv sync --frozen --python 3.11 --no-dev --cache-dir ".research-cache"
    if errorlevel 1 goto error
)
if not exist "web\dist\index.html" (
    pushd web
    call npm.cmd ci --no-fund --no-audit
    if errorlevel 1 goto error
    call npm.cmd run build
    if errorlevel 1 goto error
    popd
)
echo QQPoker - http://127.0.0.1:8765/
".venv\Scripts\python.exe" -X utf8 server.py --open
if errorlevel 1 goto error
exit /b 0
:error
echo Failed to start QQPoker. Check the error above.
pause
exit /b 1
