"""Avvia Coloring Book Studio sul tuo computer e apre il browser quando l'app è pronta.

Si può avviare da avvia.bat / avvia.command (con la finestra del terminale) oppure dall'icona
sul desktop (senza finestre: i messaggi vanno in data/app.log).
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = os.environ.get("HOST", "127.0.0.1")  # raggiungibile solo da questo computer
PREFERRED_PORT = int(os.environ.get("PORT", "8000"))
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
RUNNING = DATA_DIR / "running.json"
NO_CONSOLE = sys.stdout is None or os.environ.get("APP_NO_CONSOLE") == "1"
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def redirect_output() -> None:
    """Avviata dall'icona non c'è una finestra: scrivi i messaggi in data/app.log."""
    log = DATA_DIR / "app.log"
    if log.exists() and log.stat().st_size > 2_000_000:
        log.replace(DATA_DIR / "app.old.log")
    f = open(log, "a", encoding="utf-8", buffering=1)
    f.write(f"\n=== Avvio {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
    sys.stdout = sys.stderr = f


def show_error(text: str) -> None:
    """Senza finestra, l'errore di avvio si mostra come pagina nel browser."""
    import html
    page = DATA_DIR / "errore-avvio.html"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><title>Errore di avvio</title>
<body style="font-family:system-ui;background:#0c0c11;color:#ececf1;padding:40px;max-width:900px;margin:auto">
<h1>Coloring Book Studio non è riuscita a partire</h1>
<p>Prova ad avviarla con <b>avvia.bat</b> (Windows) o <b>avvia.command</b> (Mac) dalla sua cartella:
controlla e reinstalla quello che manca. Se l'errore resta, copia il testo qui sotto e mandalo a chi ti assiste.</p>
<pre style="background:#14141b;padding:16px;border-radius:10px;white-space:pre-wrap">{html.escape(text)}</pre></body>""",
                    encoding="utf-8")
    webbrowser.open(page.as_uri())


def ensure_requirements() -> None:
    """Dopo un aggiornamento le librerie potrebbero essere cambiate: installale (una volta sola)."""
    req = ROOT / "requirements.txt"
    marker = ROOT / ".venv" / ".requirements-ok"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    if marker.exists() and marker.read_text().strip() == digest:
        return
    print("  Aggiorno le librerie…", flush=True)
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(req)],
                       capture_output=True, text=True, **NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("Installazione delle librerie non riuscita:\n" + (r.stderr or r.stdout)[-2000:])
    marker.write_text(digest)


def already_running() -> str | None:
    """Se l'app è già accesa (es. doppio clic sull'icona due volte), restituisci il suo indirizzo."""
    try:
        port = json.loads(RUNNING.read_text())["port"]
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/ping", timeout=1.5) as r:
            if json.load(r).get("ok"):
                return f"http://{HOST}:{port}"
    except (OSError, ValueError, KeyError):
        pass
    return None


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def choose_port() -> int:
    for port in range(PREFERRED_PORT, PREFERRED_PORT + 20):
        if port_free(port):
            if port != PREFERRED_PORT:
                print(f"  La porta {PREFERRED_PORT} è occupata da un altro programma: uso la {port}.")
            return port
    raise RuntimeError(f"Nessuna porta libera tra {PREFERRED_PORT} e {PREFERRED_PORT + 19}.")


def open_browser_when_ready(url: str, port: int) -> None:
    """Apre il browser solo quando il server risponde davvero (al primo avvio può servire un po')."""
    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=1):
                break
        except OSError:
            time.sleep(0.5)
    else:
        print(f"  [!] L'app non risponde ancora: prova ad aprire a mano {url}")
        return
    print(f"  Pronta! Apro il browser su {url}", flush=True)
    webbrowser.open(url)


def main() -> None:
    if NO_CONSOLE:
        redirect_output()
    url = already_running()
    if url:
        print(f"  L'app è già aperta: apro il browser su {url}")
        if os.environ.get("NO_BROWSER") != "1":
            webbrowser.open(url)
        return

    try:
        ensure_requirements()
        import uvicorn

        from app import lifecycle
        from app.main import app
        port = choose_port()
    except Exception:  # noqa: BLE001
        text = traceback.format_exc()
        print(text)
        print("\n  [!] L'app non è riuscita a partire: copia il testo qui sopra e mandalo a chi ti assiste.")
        if NO_CONSOLE:
            show_error(text)
        sys.exit(1)

    url = f"http://{HOST}:{port}"
    # Allo spegnimento non aspettare più di 3 secondi le connessioni ancora aperte del browser.
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning",
                                           timeout_graceful_shutdown=3))

    def watchdog() -> None:
        # Spegne il server quando chiudi l'app o il browser (vedi app/lifecycle.py).
        while not server.should_exit:
            time.sleep(0.5)
            try:
                reason = lifecycle.should_stop()
            except Exception as e:  # noqa: BLE001 - il controllo non deve mai fermarsi
                print(f"  [controllo spegnimento] {e}")
                continue
            if reason:
                print(f"\n  App chiusa: {reason}.", flush=True)
                server.should_exit = True
                # Rete di sicurezza: se qualcosa trattiene il server, esci comunque.
                threading.Timer(8, lambda: os._exit(0)).start()

    threading.Thread(target=watchdog, daemon=True).start()
    if os.environ.get("NO_BROWSER") != "1":
        threading.Thread(target=open_browser_when_ready, args=(url, port), daemon=True).start()
    print(f"  Coloring Book Studio su {url}")
    print("  Per chiuderla usa «Chiudi app» nella pagina, oppure chiudi il browser.\n", flush=True)
    RUNNING.write_text(json.dumps({"port": port, "pid": os.getpid()}))
    try:
        server.run()
    finally:
        RUNNING.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
