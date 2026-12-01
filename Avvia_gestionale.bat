@echo off
rem Avvia il gestionale gare: cruscotto (http://localhost:8501) e pianificatore dei giri automatici
rem (06:00 ricerca e schede, 22:00 schede; il giro del mattino saltato parte appena si apre).
rem Tutto gira dentro questa finestra: chiudendola si ferma tutto. Nessuna modifica al sistema.
cd /d "%~dp0"
title Gestionale gare - chiudere questa finestra per fermare tutto
if not exist ".venv\Scripts\python.exe" (
  echo Manca l'ambiente Python in "%~dp0.venv": vedi README, sezione Avvio.
  pause
  exit /b 1
)
echo Gestionale gare: cruscotto su http://localhost:8501 e giri automatici alle 06:00 e alle 22:00.
echo Chiudere questa finestra per fermare tutto.
echo.
start "" /b ".venv\Scripts\python.exe" -m gare.pianificatore
start "" /b cmd /c "timeout /t 6 /nobreak >nul & start "" http://localhost:8501"
".venv\Scripts\python.exe" -m streamlit run cruscotto.py --server.address localhost --server.port 8501 --server.headless true --browser.gatherUsageStats false --client.toolbarMode minimal
