@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Coloring Book Studio

echo.
echo  ==== Coloring Book Studio ====
echo.

REM --- 1. Python --------------------------------------------------------------
set "PY="
set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
py -3 -c "%CHECK%" >nul 2>&1 && set "PY=py -3"
if not defined PY (
  python -c "%CHECK%" >nul 2>&1 && set "PY=python"
)
if defined PY goto python_ok

py -3 --version >nul 2>&1 && echo  [!] Python trovato ma troppo vecchio: serve 3.11 o piu' recente.
python --version >nul 2>&1 && echo  [!] Python trovato ma troppo vecchio: serve 3.11 o piu' recente.
echo  [!] Serve Python 3.11 o piu' recente su questo PC.
echo.
where winget >nul 2>&1
if errorlevel 1 goto python_manual
choice /c SN /m "      Vuoi che lo installi adesso (Python 3.12)"
if errorlevel 2 goto python_manual
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
echo.
echo  Installazione finita. CHIUDI questa finestra e fai di nuovo doppio clic su avvia.bat.
pause
exit /b

:python_manual
echo      Scaricalo da https://www.python.org/downloads/
echo      Durante l'installazione spunta "Add python.exe to PATH".
echo      Poi chiudi questa finestra e riapri avvia.bat.
start "" https://www.python.org/downloads/
pause
exit /b

:python_ok
for /f "delims=" %%v in ('%PY% --version') do echo  [ok] %%v

REM --- 2. Ambiente e librerie -------------------------------------------------
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "%CHECK%" >nul 2>&1 || rmdir /s /q .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo  Prima installazione: preparo l'ambiente, serve qualche minuto...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo  [!] Non riesco a creare l'ambiente Python. Reinstalla Python da python.org.
    pause
    exit /b
  )
)
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo  [!] Installazione delle librerie non riuscita. Controlla la connessione a internet e riprova.
  pause
  exit /b
)
echo  [ok] Librerie installate

REM --- 3. Claude Code e Codex (solo avvisi: l'app parte comunque) -------------
set "WARN="
where claude >nul 2>&1
if errorlevel 1 (
  set "WARN=1"
  echo  [!] Claude Code non trovato. Installa Node.js da https://nodejs.org e poi in un terminale:
  echo        npm install -g @anthropic-ai/claude-code
  echo        claude          ^(per fare il login con l'abbonamento Claude^)
) else (
  echo  [ok] Claude Code trovato
)
where codex >nul 2>&1
if errorlevel 1 (
  set "WARN=1"
  echo  [!] Codex CLI non trovato. Dopo Node.js, in un terminale:
  echo        npm install -g @openai/codex
  echo        codex login     ^(scegli "Sign in with ChatGPT"^)
  echo      Oppure nelle Impostazioni dell'app scegli la modalita' manuale.
) else (
  echo  [ok] Codex CLI trovato
)

REM --- 4. Icona sul desktop (creata o aggiornata a ogni avvio da qui) -----------
".venv\Scripts\python.exe" -m app.desktop install
echo  Da ora puoi aprire l'app con l'icona "Coloring Book Studio" sulla Scrivania o nel menu Start.

REM --- 5. Avvio senza finestra: questa finestra si chiude da sola --------------
if defined WARN (
  echo.
  echo  Leggi gli avvisi qui sopra, poi premi un tasto per aprire l'app.
  pause >nul
)
echo.
echo  Apro l'app... questa finestra si chiude da sola.
REM pythonw: l'app gira senza finestra nera. Eventuali errori si aprono nel browser
REM e restano nel file data\app.log.
start "" ".venv\Scripts\pythonw.exe" run.py
timeout /t 2 /nobreak >nul
exit
