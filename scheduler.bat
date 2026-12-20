@echo off
title Liminiq Lead Engine Scheduler
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found.
    echo Run: python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Starting Liminiq Lead Engine Background Scheduler (IST)...
".venv\Scripts\python.exe" run_scheduler.py
pause
