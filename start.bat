@echo off
REM Starts Fillers on this PC (http://127.0.0.1:8765) and opens it in your browser.
cd /d "%~dp0"
if not exist backend\.venv\Scripts\python.exe (
  echo First run: setting up...
  call setup.bat || exit /b 1
)
title Fillers
backend\.venv\Scripts\python -m textcut
