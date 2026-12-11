#!/usr/bin/env bash
# Avvio su macOS/Linux:  ./avvia.sh
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Prima installazione..."
  python3 -m venv .venv
fi
source .venv/bin/activate
pip install -q -r requirements.txt
python run.py
