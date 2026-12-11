"""
Quando spegnere l'app da sola.

- Pulsante "Chiudi app": spegnimento immediato.
- Scheda o browser chiusi: la pagina avvisa con un ultimo messaggio ("bye"); se entro
  qualche secondo nessuna scheda dell'app si rifà viva (ricaricare o cambiare pagina
  la fa rifare viva subito), l'app si spegne.
- Nessun segno di vita per 10 minuti (es. browser chiuso di colpo): l'app si spegne.
Mai mentre sta generando o controllando pagine, o sta eseguendo una richiesta.
"""
import threading
import time

BYE_GRACE = 15        # secondi dopo la chiusura della scheda
IDLE_TIMEOUT = 600    # secondi senza alcuna scheda aperta

_lock = threading.Lock()
_state = {"last_seen": time.time(), "bye_at": 0.0, "stop": False, "active": 0, "window": False, "focus": False}


def set_window_mode(on: bool) -> None:
    """Nella finestra dell'app la chiusura la decide la finestra stessa: niente spegnimenti automatici."""
    _state["window"] = on


def request_focus() -> None:
    _state["focus"] = True


def take_focus_request() -> bool:
    """True una volta sola dopo ogni richiesta di riportare in primo piano la finestra."""
    asked, _state["focus"] = _state["focus"], False
    return asked


def seen() -> None:
    _state["last_seen"] = time.time()


def bye() -> None:
    _state["bye_at"] = time.time()


def request_stop() -> None:
    _state["stop"] = True


def begin_request() -> None:
    with _lock:
        _state["active"] += 1


def end_request() -> None:
    with _lock:
        _state["active"] -= 1


def busy() -> bool:
    from . import worker
    from .db import one

    if _state["active"] > 0 or worker.any_running():
        return True
    return bool(one("SELECT 1 AS x FROM pages WHERE status IN ('generating', 'reviewing') LIMIT 1"))


def should_stop() -> str | None:
    """Motivo dello spegnimento, oppure None se l'app deve restare accesa."""
    if _state["stop"]:
        return "chiusa dal pulsante «Chiudi app»"
    if _state["window"] or busy():
        return None
    now = time.time()
    if _state["bye_at"] > _state["last_seen"] and now - _state["bye_at"] > BYE_GRACE:
        return "il browser è stato chiuso"
    if now - _state["last_seen"] > IDLE_TIMEOUT:
        return "nessuna scheda dell'app aperta da 10 minuti"
    return None
