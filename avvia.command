#!/bin/bash
# Coloring Book Studio — avvio su macOS (doppio clic nel Finder) e Linux (./avvia.sh).
cd "$(dirname "$0")" || exit 1
printf '\033]0;Coloring Book Studio\007'

pausa() { echo; read -r -p "  Premi Invio per chiudere..." _; }

# Il doppio clic nel Finder non carica il PATH del terminale: aggiungi i percorsi
# dove di solito stanno Homebrew, Node.js, Claude Code e Codex.
for d in /opt/homebrew/bin /usr/local/bin "$HOME/.local/bin" "$HOME/.npm-global/bin" "$HOME/.volta/bin"; do
  [ -d "$d" ] && case ":$PATH:" in *":$d:"*) ;; *) PATH="$d:$PATH" ;; esac
done
# shellcheck disable=SC1091
if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh" >/dev/null 2>&1; fi
export PATH

echo
echo "  ==== Coloring Book Studio ===="
echo

# --- 1. Python 3.11 o più recente ------------------------------------------------
PY=""
for cand in python3.13 python3.12 python3.11 python3 \
            /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1 &&
     "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
    PY="$(command -v "$cand")"
    break
  fi
done

if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1 && python3 --version >/dev/null 2>&1; then
    echo "  [!] Python trovato ma troppo vecchio ($(python3 --version 2>&1)): serve 3.11 o più recente."
  else
    echo "  [!] Python non è installato su questo computer."
  fi
  echo
  if command -v brew >/dev/null 2>&1; then
    read -r -p "      Vuoi che lo installi adesso con Homebrew (Python 3.12)? [s/N] " r
    if [[ "$r" =~ ^[sS] ]]; then
      brew install python@3.12 && echo && echo "  Fatto. Chiudi questa finestra e riapri avvia.command."
      pausa; exit 0
    fi
  fi
  echo "      Scarica Python 3.12 da https://www.python.org/downloads/ e installalo,"
  echo "      poi chiudi questa finestra e riapri avvia.command."
  if command -v open >/dev/null 2>&1; then open "https://www.python.org/downloads/"; fi
  pausa; exit 1
fi
echo "  [ok] $("$PY" --version 2>&1)"

# --- 2. Ambiente e librerie --------------------------------------------------------
VENV_PY=".venv/bin/python"
if [ -x "$VENV_PY" ] && ! "$VENV_PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
  rm -rf .venv   # ambiente creato con un Python vecchio: lo rifaccio
fi
if [ ! -x "$VENV_PY" ]; then
  echo "  Prima installazione: preparo l'ambiente, serve qualche minuto..."
  if ! "$PY" -m venv .venv; then
    echo "  [!] Non riesco a creare l'ambiente Python. Reinstalla Python da python.org."
    pausa; exit 1
  fi
fi
if ! "$VENV_PY" -m pip install -q --disable-pip-version-check -r requirements.txt; then
  echo "  [!] Installazione delle librerie non riuscita. Controlla la connessione a internet e riprova."
  pausa; exit 1
fi
echo "  [ok] Librerie installate"

# --- 3. Claude Code e Codex (solo avvisi: l'app parte comunque) ------------------
WARN=""
if command -v claude >/dev/null 2>&1; then
  echo "  [ok] Claude Code trovato"
else
  WARN=1
  echo "  [!] Claude Code non trovato. Installa Node.js da https://nodejs.org e poi nel Terminale:"
  echo "        npm install -g @anthropic-ai/claude-code"
  echo "        claude          (per fare il login con l'abbonamento Claude)"
fi
if command -v codex >/dev/null 2>&1; then
  echo "  [ok] Codex CLI trovato"
else
  WARN=1
  echo "  [!] Codex CLI non trovato. Dopo Node.js, nel Terminale:"
  echo "        npm install -g @openai/codex"
  echo "        codex login     (scegli \"Sign in with ChatGPT\")"
  echo "      Oppure nelle Impostazioni dell'app scegli la modalità manuale."
fi

# --- 4. Icona sul desktop (creata o aggiornata a ogni avvio da qui) -------------------
"$VENV_PY" -m app.desktop install
echo "  Da ora puoi aprire l'app con l'icona «Coloring Book Studio» sulla Scrivania o in Applicazioni."

# --- 5. Avvio -----------------------------------------------------------------------
# Lanciato dal proprio terminale (./avvia.sh): l'app resta in primo piano con i suoi messaggi.
if [ -n "$AVVIO_DA_TERMINALE" ]; then
  echo
  "$VENV_PY" run.py
  exit $?
fi

if [ -n "$WARN" ]; then
  echo
  read -r -p "  Leggi gli avvisi qui sopra, poi premi Invio per aprire l'app. " _
fi
echo
echo "  Apro l'app... questa finestra si chiude da sola."
APP_BUNDLE="$HOME/Applications/Coloring Book Studio.app"
if [ "$(uname)" = "Darwin" ] && [ -d "$APP_BUNDLE" ]; then
  open "$APP_BUNDLE"           # l'app parte per conto suo, senza Terminale
else
  # Senza l'app per Mac (o su Linux): avvio staccato dal terminale, messaggi in data/app.log.
  APP_NO_CONSOLE=1 nohup "$VENV_PY" run.py >/dev/null 2>&1 &
  disown
fi
sleep 1

# Chiudi questa finestra del Terminale (solo se aperta con doppio clic su avvia.command).
# Lo fa un processo staccato dal terminale, dopo che questo script è terminato,
# così il Terminale non chiede conferma per "processi in esecuzione".
if [ "$(uname)" = "Darwin" ] && [ "$TERM_PROGRAM" = "Apple_Terminal" ]; then
  "$VENV_PY" - "$(tty)" >/dev/null 2>&1 <<'PYEOF' &
import os, subprocess, sys, time
if os.fork():          # il genitore esce subito: lo script può terminare
    sys.exit(0)
os.setsid()            # nessun terminale associato: il Terminale non lo conta come processo attivo
time.sleep(0.3)
# Chiude la finestra solo quando il Terminale ha davvero finito (scheda non più "occupata"):
# se la chiudesse prima, il Terminale chiederebbe conferma e la finestra resterebbe aperta.
script = """
on run argv
  set target to item 1 of argv
  tell application "Terminal"
    repeat 40 times
      set found to false
      repeat with w in windows
        repeat with t in tabs of w
          if tty of t is target then
            set found to true
            if not (busy of t) then
              close w
              return
            end if
          end if
        end repeat
      end repeat
      if not found then return
      delay 0.25
    end repeat
  end tell
end run
"""
subprocess.run(["osascript", "-e", script, sys.argv[1]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PYEOF
fi
exit 0
