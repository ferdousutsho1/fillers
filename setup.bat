@echo off
REM One-time setup: Python environment for the backend, then the frontend build.
setlocal
cd /d "%~dp0"

if not exist backend\.venv (
  py -3.10 -m venv backend\.venv || goto :error
)
backend\.venv\Scripts\python -m pip install --upgrade pip >nul
backend\.venv\Scripts\python -m pip install -e "backend[dev]" || goto :error

if exist frontend\package.json (
  pushd frontend
  call npm ci || call npm install || goto :error
  call npm run build || goto :error
  popd
)

echo.
echo Setup complete. Run start.bat to open TextCut.
exit /b 0

:error
echo Setup failed. See the messages above.
exit /b 1
