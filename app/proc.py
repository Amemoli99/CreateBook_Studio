"""Avvio di programmi esterni (Claude Code, Codex) senza far comparire finestre su Windows."""
import os
import subprocess

# Avviata dall'icona l'app non ha una finestra: su Windows ogni comando aprirebbe una finestra nera.
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
