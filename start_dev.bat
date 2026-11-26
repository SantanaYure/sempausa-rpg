@echo off
cd /d "%~dp0"
title SemPausa RPG Launcher
echo ========================================================
echo  Iniciando SemPausa RPG (Backend + Frontend)
echo ========================================================

start "SemPausa - Backend (:8001)" cmd /k ".venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8001"
start "SemPausa - Frontend (:5173)" cmd /k "npm --prefix frontend run dev"

echo.
echo Servidores inicializados em janelas separadas:
echo - Frontend: http://localhost:5173
echo - Backend:  http://127.0.0.1:8001
echo.
echo Voce pode fechar esta janela se desejar.
pause
