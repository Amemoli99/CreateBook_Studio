@echo off
REM Avvio su Windows: doppio clic su questo file.
cd /d "%~dp0"
if not exist .venv (
  echo Prima installazione...
  py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
python run.py
pause
