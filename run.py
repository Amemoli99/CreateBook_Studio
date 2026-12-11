"""Avvia Coloring Book Studio sul tuo PC e apre il browser."""
import os
import threading
import webbrowser

import uvicorn

HOST = os.environ.get("HOST", "127.0.0.1")  # solo questo PC
PORT = int(os.environ.get("PORT", "8000"))

if __name__ == "__main__":
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://{HOST}:{PORT}")).start()
    print(f"Coloring Book Studio su http://{HOST}:{PORT}  (Ctrl+C per fermare)")
    uvicorn.run("app.main:app", host=HOST, port=PORT)
