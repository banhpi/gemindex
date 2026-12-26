@echo off
setlocal
cd /d "%~dp0"
title GemMiner Companion (web)

REM --- first-run dependency check -------------------------------------------
python -c "import fastapi, uvicorn, multipart" >nul 2>&1
if errorlevel 1 (
  echo Installing Python dependencies for first-time setup...
  python -m pip install -r requirements.txt
)

REM --- launch backend, then open the browser --------------------------------
set PORT=8000
set URL=http://127.0.0.1:%PORT%

REM Open the browser just after uvicorn binds
start "GemMiner" cmd /c "timeout /t 2 /nobreak >nul && start ""%URL%"""

REM Keep the console window open; closing it stops the server
python -m uvicorn server:app --host 127.0.0.1 --port %PORT%
echo.
echo Server stopped.
endlocal