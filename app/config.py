"""Percorsi, impostazioni modificabili dalla pagina Impostazioni e segreto di sessione."""
import json
import os
import secrets
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("DATA_DIR", ROOT / "data")).resolve()
IMAGES_DIR = DATA_DIR / "images"
DB_PATH = DATA_DIR / "app.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
SECRET_PATH = DATA_DIR / "secret.key"

DATA_DIR.mkdir(parents=True, exist_ok=True)
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    # "codex": immagini generate da Codex CLI con il tuo abbonamento ChatGPT (automatico).
    # "manual": copi il prompt in ChatGPT e carichi l'immagine.
    # "api": l'app chiama le API di OpenAI (a consumo, con chiave API).
    "openai_mode": "codex",
    "codex_bin": "codex",
    "openai_api_key": "",
    "openai_image_model": "gpt-image-2",
    "claude_bin": "claude",
    "claude_model": "",  # vuoto = modello predefinito del tuo piano in Claude Code
    "max_auto_retries": 2,
}

_lock = threading.Lock()


def load_settings() -> dict:
    with _lock:
        if SETTINGS_PATH.exists():
            try:
                return {**DEFAULTS, **json.loads(SETTINGS_PATH.read_text("utf-8"))}
            except json.JSONDecodeError:
                pass
        return dict(DEFAULTS)


def save_settings(changes: dict) -> dict:
    current = load_settings()
    current.update({k: v for k, v in changes.items() if k in DEFAULTS})
    with _lock:
        SETTINGS_PATH.write_text(json.dumps(current, indent=2), "utf-8")
        try:
            os.chmod(SETTINGS_PATH, 0o600)  # contiene la chiave OpenAI
        except OSError:
            pass
    return current


def session_secret() -> str:
    if not SECRET_PATH.exists():
        SECRET_PATH.write_text(secrets.token_urlsafe(48), "utf-8")
        try:
            os.chmod(SECRET_PATH, 0o600)
        except OSError:
            pass
    return SECRET_PATH.read_text("utf-8").strip()
