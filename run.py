"""Avvia Coloring Book Studio sul tuo computer e apre il browser quando l'app è pronta."""
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser

HOST = os.environ.get("HOST", "127.0.0.1")  # raggiungibile solo da questo computer
PREFERRED_PORT = int(os.environ.get("PORT", "8000"))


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
    print(f"  [!] Nessuna porta libera tra {PREFERRED_PORT} e {PREFERRED_PORT + 19}.")
    sys.exit(1)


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
    print(f"  Pronta! Apro il browser su {url}")
    webbrowser.open(url)


def main() -> None:
    # Carica l'app prima del server: se manca qualcosa l'errore si vede subito e in chiaro.
    try:
        import uvicorn

        from app.main import app
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print("\n  [!] L'app non è riuscita a partire: copia il testo qui sopra e mandalo a chi ti assiste.")
        sys.exit(1)

    from app import lifecycle

    port = choose_port()
    url = f"http://{HOST}:{port}"
    # Allo spegnimento non aspettare più di 3 secondi le connessioni ancora aperte del browser.
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning", timeout_graceful_shutdown=3))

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
    print("  Per chiuderla usa «Chiudi app» nella pagina, oppure chiudi il browser.\n")
    server.run()


if __name__ == "__main__":
    main()
