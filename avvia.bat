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
where claude >nul 2>&1
if errorlevel 1 (
  echo  [!] Claude Code non trovato. Installa Node.js da https://nodejs.org e poi in un terminale:
  echo        npm install -g @anthropic-ai/claude-code
  echo        claude          ^(per fare il login con l'abbonamento Claude^)
) else (
  echo  [ok] Claude Code trovato
)
where codex >nul 2>&1
if errorlevel 1 (
  echo  [!] Codex CLI non trovato. Dopo Node.js, in un terminale:
  echo        npm install -g @openai/codex
  echo        codex login     ^(scegli "Sign in with ChatGPT"^)
  echo      Oppure nelle Impostazioni dell'app scegli la modalita' manuale.
) else (
  echo  [ok] Codex CLI trovato
)

REM --- 4. Icona sul desktop (creata o aggiornata a ogni avvio da qui) -----------
".venv\Scripts\python.exe" -m app.desktop install
echo  Da ora puoi aprire l'app con l'icona "Coloring Book Studio" sulla Scrivania o nel menu Start:
echo  si avvia senza questa finestra.

REM --- 5. Avvio ----------------------------------------------------------------
echo.
echo  Avvio dell'app: si aprira' la sua finestra.
echo  Quando chiudi l'app (pulsante "Chiudi app" o chiusura del browser) questa finestra si chiude da sola.
echo.
".venv\Scripts\python.exe" run.py
if errorlevel 1 (
  echo.
  echo  [!] L'app si e' fermata per un errore: leggi il messaggio qui sopra.
  pause
  exit /b 1
)
exit
