"""
Claude tramite Claude Code in modalità non interattiva (`claude -p`).

Usa il login e i limiti del TUO abbonamento Claude: nessuna chiave API e nessuna password
salvata nell'app. Il login si fa una volta sola lanciando `claude` nel terminale.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .config import load_settings
from .proc import NO_WINDOW

T = TypeVar("T", bound=BaseModel)

# Poche chiamate in parallelo: l'abbonamento ha limiti di utilizzo.
_slots = threading.Semaphore(2)


class ClaudeError(Exception):
    pass


def claude_path() -> str | None:
    return shutil.which(load_settings()["claude_bin"] or "claude")


def ask(system: str, prompt: str, schema: type[T], read_dir: Path | None = None, timeout: int = 300) -> T:
    exe = claude_path()
    if not exe:
        raise ClaudeError(
            "Claude Code non trovato. Installalo, poi apri un terminale e lancia `claude` "
            "una volta per fare il login con il tuo abbonamento (vedi README)."
        )

    settings = load_settings()
    # Il prompt di sistema va in un file: su Windows la riga di comando ha un limite di lunghezza.
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(system)
        system_file = f.name

    args = [
        exe, "-p",
        "--output-format", "json",
        "--json-schema", json.dumps(schema.model_json_schema()),
        "--system-prompt-file", system_file,
        "--no-session-persistence",
    ]
    if settings["claude_model"]:
        args += ["--model", settings["claude_model"]]
    if read_dir:
        # Può solo leggere file, e solo in questa cartella (serve per guardare le immagini).
        args += ["--tools", "Read", "--allowedTools", "Read", "--add-dir", str(read_dir), "--permission-mode", "dontAsk"]
    else:
        args += ["--tools", ""]

    try:
        with _slots:
            proc = subprocess.run(
                args,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=str(read_dir or tempfile.gettempdir()),
                **NO_WINDOW,
            )
    except subprocess.TimeoutExpired:
        raise ClaudeError("Claude non ha risposto in tempo.")
    finally:
        os.unlink(system_file)

    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        detail = (proc.stderr or proc.stdout).strip()[:500]
        raise ClaudeError(f"Claude Code non ha risposto correttamente: {detail or proc.returncode}")

    if result.get("is_error") or result.get("subtype") != "success":
        raise ClaudeError(
            f"Claude Code: {result.get('result') or result.get('subtype')}. "
            "Se hai raggiunto i limiti dell'abbonamento, riprova più tardi."
        )

    data = result.get("structured_output")
    if data is None:
        try:
            data = json.loads(result.get("result") or "null")
        except json.JSONDecodeError:
            raise ClaudeError("Claude non ha restituito dati strutturati.")
    try:
        return schema.model_validate(data)
    except ValidationError as e:
        raise ClaudeError(f"Risposta di Claude in un formato inatteso: {e.errors()[0]['msg']}")


class _Ping(BaseModel):
    ok: bool


def check() -> tuple[bool, str]:
    """Verifica che Claude Code sia installato e collegato all'abbonamento."""
    exe = claude_path()
    if not exe:
        return False, "Claude Code non è installato o non è nel PATH."
    try:
        version = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30, **NO_WINDOW).stdout.strip()
        ask("Rispondi con ok=true.", "ping", _Ping, timeout=120)
        return True, f"Collegato ({version})"
    except (ClaudeError, OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
