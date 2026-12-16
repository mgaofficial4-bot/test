@echo off
title Hammer Option Scalp (Port 8140)
cd /d "%~dp0"

echo Starting Hammer Option Scalp on http://127.0.0.1:8140 ...

powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8140/api/state' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
if %errorlevel%==0 (
    echo Hammer Option Scalp is already running! Opening browser...
    start "" http://127.0.0.1:8140
    exit /b 0
)

set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=C:\Users\kingp\OneDrive\Desktop\my-orderbook\nifty-reversal-radar\.venv\Scripts\python.exe"

start "" powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 30; $i++) { try { Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8140/api/state' -TimeoutSec 1 | Out-Null; Start-Process 'http://127.0.0.1:8140'; exit 0 } catch { Start-Sleep -Milliseconds 500 } }"

"%PY_EXE%" -m uvicorn app.server:app --host 127.0.0.1 --port 8140
pause
