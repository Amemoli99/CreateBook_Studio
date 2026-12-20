"""
Il "dialogo" tra i due pannelli: Claude chiede un disegno, OpenAI lo produce
(in automatico via API oppure tramite te in ChatGPT), Claude lo controlla e decide se rifarlo.
"""
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import ai, images, postpro
from .config import load_settings
from .db import book_pages, log, one, update_page, execute

_running: dict[str, threading.Event] = {}  # book_id -> segnale di stop
_lock = threading.Lock()


def is_manual() -> bool:
    return load_settings()["openai_mode"] == "manual"


def any_running() -> bool:
    return bool(_running)


def is_running(book_id: str) -> bool:
    return book_id in _running


def stop(book_id: str) -> None:
    ev = _running.get(book_id)
    if ev:
        ev.set()


def _book(book_id: str) -> dict:
    return one("SELECT * FROM books WHERE id = ?", book_id)


def _page(page_id: str) -> dict:
    return one("SELECT * FROM pages WHERE id = ?", page_id)


def _short(text: str, n: int = 160) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


# --- Una pagina --------------------------------------------------------------------------

def request_page(page_id: str, user_id: int) -> None:
    """Claude manda la richiesta di disegno al pannello OpenAI."""
    page, settings = _page(page_id), load_settings()
    book = _book(page["book_id"])
    prompt = images.page_prompt(page["scene"], book["style_rules"], book["age"])
    log(book["id"], "claude", "claude", f"→ OpenAI: disegna la pagina {page['position']} «{page['title']}»")

    if settings["openai_mode"] == "manual":
        update_page(page_id, status="waiting")
        log(book["id"], "openai", "system",
            f"Richiesta per la pagina {page['position']} «{page['title']}». Copia il prompt in ChatGPT, "
            "poi trascina qui l'immagine ottenuta.")
        return

    update_page(page_id, status="generating")
    log(book["id"], "openai", "claude", f"Pagina {page['position']}: {_short(page['scene'], 300)}")
    try:
        data = images.generate(prompt, user_id)
    except Exception as e:  # noqa: BLE001 - mostriamo l'errore nel pannello
        update_page(page_id, status="todo")
        log(book["id"], "openai", "system", f"Errore OpenAI sulla pagina {page['position']}: {e}")
        raise
    receive_image(page_id, data, user_id)


def discard_image(page_id: str, who: str = "user") -> None:
    """Elimina il disegno: la pagina torna da fare (puoi rigenerarla o eliminarla)."""
    page = _page(page_id)
    postpro.delete_files(page)
    update_page(page_id, file=None, original_file=None, edits=None, status="todo", review=None, attempts=0, in_book=0)
    log(page["book_id"], "claude", "system" if who == "user" else "claude",
        f"Immagine della pagina {page['position']} scartata ed eliminata.")


def receive_image(page_id: str, data: bytes, user_id: int) -> None:
    """Un'immagine è arrivata (dalle API o caricata da te): preparala e falla controllare a Claude."""
    page = _page(page_id)
    book = _book(page["book_id"])
    orig_name, name = postpro.store_new_image(page_id, data)
    update_page(page_id, file=name, original_file=orig_name, edits=None, status="reviewing")
    postpro.delete_files(page)  # immagini del tentativo precedente
    log(book["id"], "openai", "openai", f"Pagina {page['position']} pronta, inviata a Claude per il controllo.", image=name)
    review(page_id, user_id)


def review(page_id: str, user_id: int) -> None:
    page = _page(page_id)
    book = _book(page["book_id"])
    log(book["id"], "claude", "claude", f"Controllo la pagina {page['position']}…")
    try:
        result = ai.review_page(page["file"], page["scene"], book["age"], book["style_rules"])
    except Exception as e:  # noqa: BLE001
        update_page(page_id, status="rejected", in_book=0,
                    review=json.dumps({"ok": False, "problems": [f"Controllo non riuscito: {e}"]}))
        log(book["id"], "claude", "system", f"Non sono riuscito a controllare la pagina {page['position']}: {e}")
        return

    attempts = page["attempts"] + 1
    if result.ok:
        update_page(page_id, status="ok", review=result.model_dump_json(), attempts=attempts, in_book=1)
        log(book["id"], "claude", "claude", f"✓ Pagina {page['position']} approvata e messa nel libro.", image=page["file"])
        return

    problems = "; ".join(result.problems) or "non adatta alla stampa"
    update_page(page_id, status="rejected", review=result.model_dump_json(), attempts=attempts,
                scene=result.fixed_scene or page["scene"], in_book=0)
    log(book["id"], "claude", "claude", f"✗ Pagina {page['position']}: {problems}", image=page["file"])

    settings = load_settings()
    if not is_manual() and attempts <= int(settings["max_auto_retries"]):
        log(book["id"], "claude", "claude", f"Riscrivo la scena e chiedo un nuovo tentativo ({attempts}/{settings['max_auto_retries']}).")
        update_page(page_id, status="todo")
        request_page(page_id, user_id)
    elif is_manual():
        log(book["id"], "claude", "claude", "Ho riscritto la scena: puoi rigenerarla, oppure metterla nel libro lo stesso.")


# --- Tutto il libro ----------------------------------------------------------------------

def _todo(book_id: str) -> list[dict]:
    return [p for p in book_pages(book_id) if p["status"] in ("todo", "rejected")]


def start_book(book_id: str, user_id: int, only: list[str] | None = None) -> str:
    """Avvia la generazione delle pagine non ancora approvate. Ritorna un messaggio per l'interfaccia."""
    pages = [p for p in _todo(book_id) if not only or p["id"] in only]
    if not pages:
        return "Non ci sono pagine da generare."

    if is_manual():
        # Modalità manuale: una richiesta alla volta, la successiva parte quando carichi l'immagine.
        if any(p["status"] == "waiting" for p in book_pages(book_id)):
            return "C'è già una richiesta in attesa nel pannello OpenAI."
        request_page(pages[0]["id"], user_id)
        return "Richiesta inviata al pannello OpenAI."

    with _lock:
        if book_id in _running:
            return "La generazione è già in corso."
        stop_ev = threading.Event()
        _running[book_id] = stop_ev

    def run():
        log(book_id, "claude", "claude", f"Inizio: {len(pages)} pagine da disegnare.")
        try:
            def one_page(p):
                if stop_ev.is_set():
                    return
                try:
                    request_page(p["id"], user_id)
                except images.CodexBlocked as e:
                    # Piano senza immagini, limite raggiunto o login mancante: inutile provare le altre pagine.
                    if not stop_ev.is_set():
                        stop_ev.set()
                        log(book_id, "claude", "claude", f"Mi fermo: {e}")
                except Exception:  # noqa: BLE001 - già registrato nel pannello
                    time.sleep(2)

            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(one_page, pages))
            done = sum(1 for p in book_pages(book_id) if p["status"] == "ok")
            log(book_id, "claude", "claude",
                "Interrotto." if stop_ev.is_set() else
                f"Finito. Pagine approvate: {done}/{len(book_pages(book_id))}. Decidi tu quali tenere nel libro.")
        finally:
            _running.pop(book_id, None)

    threading.Thread(target=run, daemon=True).start()
    return "Generazione avviata."


def next_manual_request(book_id: str, user_id: int) -> None:
    """In modalità manuale, dopo un'immagine caricata passa subito alla pagina successiva."""
    if not is_manual():
        return
    pages = book_pages(book_id)
    if any(p["status"] == "waiting" for p in pages):
        return
    todo = [p for p in pages if p["status"] == "todo"]
    if todo:
        request_page(todo[0]["id"], user_id)
    else:
        log(book_id, "claude", "claude", "Tutte le pagine richieste sono state elaborate.")


# --- Copertina ---------------------------------------------------------------------------

def request_cover(book_id: str, user_id: int) -> str:
    book = _book(book_id)
    log(book_id, "claude", "claude", "→ OpenAI: disegna la copertina a colori.")
    if is_manual():
        execute("UPDATE books SET cover_waiting = 1 WHERE id = ?", book_id)
        log(book_id, "openai", "system", "Richiesta per la copertina. Copia il prompt in ChatGPT e trascina qui l'immagine.")
        return "Richiesta della copertina inviata al pannello OpenAI."
    log(book_id, "openai", "claude", f"Copertina: {_short(book['cover_scene'], 300)}")

    def run():
        try:
            data = images.generate(images.cover_prompt(book["cover_scene"], book["style_rules"], book["age"]), user_id)
            receive_cover(book_id, data)
        except Exception as e:  # noqa: BLE001
            log(book_id, "openai", "system", f"Errore OpenAI sulla copertina: {e}")

    threading.Thread(target=run, daemon=True).start()
    return "Copertina in preparazione."


def receive_cover(book_id: str, data: bytes) -> None:
    book = _book(book_id)
    name = images.prepare_cover(data, f"cover-{book_id}-{uuid.uuid4().hex[:8]}.png")
    execute("UPDATE books SET cover_file = ?, cover_waiting = 0 WHERE id = ?", name, book_id)
    images.delete(book["cover_file"])
    log(book_id, "openai", "openai", "Copertina pronta.", image=name)
