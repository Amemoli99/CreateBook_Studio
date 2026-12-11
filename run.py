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


APP_NAME = "Coloring Book Studio"
APP_ID = "Local.ColoringBookStudio"  # identità dell'app per la barra delle applicazioni di Windows


def wait_until_ready(port: int, timeout: float = 120) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.3)
    return False


def window_icon() -> str:
    assets = ROOT / "assets"
    if os.name == "nt":
        return str(assets / "icon.ico")
    if sys.platform == "darwin":
        return str(assets / "icon.icns")
    return str(assets / "icon.png")


def open_window(url: str, server, lifecycle) -> None:
    """Apre l'app in una finestra propria (WebKit su Mac, Edge WebView2 su Windows).
    Blocca finché la finestra resta aperta; chiusa la finestra, si spegne tutto."""
    import webview

    if os.name == "nt":
        # Senza Edge WebView2 pywebview userebbe il vecchio motore di Internet Explorer: meglio il browser.
        from webview.platforms import winforms
        if not winforms.is_chromium:
            raise RuntimeError("Microsoft Edge WebView2 non è installato")

    webview.settings["ALLOW_DOWNLOADS"] = True                 # i PDF si salvano con la finestra di salvataggio
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # KDP, ChatGPT, Amazon: nel tuo browser

    if sys.platform == "darwin":
        # Nel menu in alto mostra il nome dell'app invece di "Python".
        try:
            from Foundation import NSBundle, NSProcessInfo
            info = NSBundle.mainBundle().infoDictionary()
            info["CFBundleName"] = APP_NAME
            info["CFBundleDisplayName"] = APP_NAME
            NSProcessInfo.processInfo().setProcessName_(APP_NAME)
        except Exception as e:  # noqa: BLE001
            print(f"  [nome app] {e}")
    elif os.name == "nt":
        # Senza un'identità propria Windows raggruppa la finestra sotto Python e ne mostra l'icona.
        # Lo stesso ID è sui collegamenti (app/desktop.py): l'icona fissata sulla barra si accende.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception as e:  # noqa: BLE001
            print(f"  [identità app] {e}")

    window = webview.create_window(APP_NAME, url, width=1440, height=920, min_size=(900, 640),
                                   background_color="#0c0c11", text_select=True,
                                   # Windows: finestra ingrandita a tutto schermo (con barra del titolo e
                                   # barra delle applicazioni visibili). Mac: dimensione normale.
                                   maximized=(os.name == "nt"))

    if sys.platform == "darwin":
        # macOS rimette l'icona di Python quando finisce di avviare il programma:
        # reimposta la nostra dopo che la finestra è comparsa (e ancora un attimo dopo, per sicurezza).
        def set_dock_icon() -> None:
            try:
                import AppKit
                image = AppKit.NSImage.alloc().initWithContentsOfFile_(window_icon())
                if image is not None:
                    AppKit.NSApplication.sharedApplication().setApplicationIconImage_(image)
            except Exception as e:  # noqa: BLE001
                print(f"  [icona Dock] {e}")

        def schedule_dock_icon() -> None:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(set_dock_icon)                     # sul thread dell'interfaccia
            threading.Timer(1.5, lambda: AppHelper.callAfter(set_dock_icon)).start()

        window.events.shown += schedule_dock_icon
        window.events.loaded += schedule_dock_icon

    def watchdog() -> None:
        while not server.should_exit:
            time.sleep(0.4)
            try:
                if lifecycle.take_focus_request():
                    window.restore()
                    window.show()
                if lifecycle.should_stop():
                    print("\n  App chiusa dal pulsante «Chiudi app».", flush=True)
                    server.should_exit = True
                    window.destroy()
            except Exception as e:  # noqa: BLE001 - il controllo non deve mai fermarsi
                print(f"  [finestra] {e}")

    threading.Thread(target=watchdog, daemon=True).start()
    lifecycle.set_window_mode(True)
    webview.start(icon=window_icon(), private_mode=False, storage_path=str(DATA_DIR / "webview"))
    # La finestra è stata chiusa
    print("  Finestra chiusa: spengo l'app.", flush=True)
    server.should_exit = True


def browser_mode(url: str, server, lifecycle, server_thread: threading.Thread) -> None:
    """Scheda del browser: l'app si spegne con «Chiudi app» o chiudendo il browser (vedi lifecycle.py)."""
    lifecycle.set_window_mode(False)
    if os.environ.get("NO_BROWSER") != "1":
        print(f"  Pronta! Apro il browser su {url}", flush=True)
        webbrowser.open(url)

    def watchdog() -> None:
        while not server.should_exit:
            time.sleep(0.5)
            try:
                reason = lifecycle.should_stop()
            except Exception as e:  # noqa: BLE001
                print(f"  [controllo spegnimento] {e}")
                continue
            if reason:
                print(f"\n  App chiusa: {reason}.", flush=True)
                server.should_exit = True

    threading.Thread(target=watchdog, daemon=True).start()
    server_thread.join()


def main() -> None:
    if NO_CONSOLE:
        redirect_output()
    url = already_running()
    if url:
        print(f"  L'app è già aperta ({url}): la riporto in primo piano.")
        try:
            urllib.request.urlopen(url + "/api/focus", timeout=2).read()
        except OSError:
            pass
        from app.config import load_settings
        if load_settings().get("window_mode") == "browser" and os.environ.get("NO_BROWSER") != "1":
            webbrowser.open(url)
        return

    try:
        ensure_requirements()
        import uvicorn

        from app import lifecycle
        from app.config import load_settings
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
    # Allo spegnimento non aspettare più di 3 secondi le connessioni ancora aperte.
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning", timeout_graceful_shutdown=3))
    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()
    RUNNING.write_text(json.dumps({"port": port, "pid": os.getpid()}))
    try:
        if not wait_until_ready(port):
            raise RuntimeError("Il server dell'app non risponde.")
        print(f"  Coloring Book Studio su {url}", flush=True)

        use_window = load_settings().get("window_mode", "app") == "app" and os.environ.get("NO_BROWSER") != "1" \
            and os.environ.get("APP_WINDOW") != "0"
        if use_window:
            try:
                print("  Apro la finestra dell'app (chiudila o usa «Chiudi app» per spegnerla).", flush=True)
                open_window(url, server, lifecycle)
            except Exception as e:  # noqa: BLE001 - senza finestra si usa il browser
                print(f"  [!] Finestra dell'app non disponibile ({e}): uso il browser.", flush=True)
                browser_mode(url, server, lifecycle, server_thread)
        else:
            print("  Per chiuderla usa «Chiudi app» nella pagina, oppure chiudi il browser.\n", flush=True)
            browser_mode(url, server, lifecycle, server_thread)
        server_thread.join(timeout=8)
    finally:
        RUNNING.unlink(missing_ok=True)
    os._exit(0)  # chiusura pulita anche se qualche thread in background è ancora attivo


if __name__ == "__main__":
    main()
