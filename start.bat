@echo off
title Liminiq Lead Engine Dashboard
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found.
    echo Run these commands in PowerShell first:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Created .env from .env.example.
    echo Please open .env and set ADMIN_INITIAL_PASSWORD before logging in.
    pause
)

echo Starting Liminiq Lead Engine at http://127.0.0.1:8501 ...
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
pause
