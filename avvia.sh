#!/bin/bash
# Avvio da terminale (macOS e Linux): stessa procedura di avvia.command.
# Lanciato dal tuo terminale: non chiudere la finestra a fine app.
AVVIO_DA_TERMINALE=1 exec "$(dirname "$0")/avvia.command" "$@"
