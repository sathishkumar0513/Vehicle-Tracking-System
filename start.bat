@echo off
setlocal

cd /d "%~dp0"
set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "FRONTEND=%ROOT%frontend"

if not exist "%ROOT%.env" if not exist "%BACKEND%\.env" (
    echo Missing .env file.
    echo Run deployment\scripts\setup_local_db.py first, or copy .env.example to .env and fill the values.
    pause
    exit /b 1
)

if not exist "%BACKEND%\.venv\Scripts\python.exe" (
    echo Creating backend virtual environment...
    python -m venv "%BACKEND%\.venv"
    if errorlevel 1 goto :error
    "%BACKEND%\.venv\Scripts\python.exe" -m pip install -r "%BACKEND%\requirements.txt"
    if errorlevel 1 goto :error
)

where pnpm >nul 2>&1
if errorlevel 1 (
    echo pnpm is not installed. Install it with: npm install -g pnpm
    pause
    exit /b 1
)

if not exist "%FRONTEND%\node_modules" (
    echo Installing frontend dependencies...
    call pnpm --dir "%FRONTEND%" install
    if errorlevel 1 goto :error
)

echo Starting alert worker (offline, stoppage) ...
start "SAJO VTS Alert Worker" /D "%BACKEND%" cmd /k ".venv\Scripts\python.exe -m app.workers.alert_worker"

echo Starting notification worker ...
start "SAJO VTS Notification Worker" /D "%BACKEND%" cmd /k ".venv\Scripts\python.exe -m app.workers.notification_worker"

echo Starting backend on http://127.0.0.1:8000 ...
start "SAJO VTS Backend" /D "%BACKEND%" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

echo Starting frontend on http://127.0.0.1:5173 ...
start "SAJO VTS Frontend" /D "%FRONTEND%" cmd /k "pnpm dev"

echo.
echo Backend:  http://127.0.0.1:8000/docs
echo Frontend: http://127.0.0.1:5173
exit /b 0

:error
echo Start failed.
pause
exit /b 1
