@echo off
rem Demo del gestionale gare: cruscotto su dati di esempio (schema "demo" del database), nessuna chiamata
rem ad API, TED o modello locale, nessun giro automatico. Prima volta: .venv\Scripts\python -m gare.carica_demo
cd /d "%~dp0"
title Gestionale gare - DEMO - chiudere questa finestra per fermare
if not exist ".venv\Scripts\python.exe" (
  echo Manca l ambiente Python in "%~dp0.venv": vedi README, sezione Avvio.
  pause
  exit /b 1
)
set MODALITA_DEMO=1
echo Demo con dati di esempio: vista 3D su http://localhost:8502/gioco, vista classica su http://localhost:8502 - chiudere questa finestra per fermare.
start "" /b cmd /c "timeout /t 6 /nobreak >nul & start "" http://localhost:8502/gioco"
".venv\Scripts\python.exe" -m streamlit run gestionale.py --server.address localhost --server.port 8502 --server.headless true --browser.gatherUsageStats false --client.toolbarMode minimal
