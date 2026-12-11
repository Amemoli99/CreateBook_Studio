"""Impostazioni, verifica dei collegamenti, segno di vita e spegnimento."""
import bcrypt
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..web import current_user, templates

from .. import claude_cli, images, lifecycle
from ..config import load_settings, save_settings
from ..db import execute, one
from .auth import _hash

router = APIRouter()


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, user: dict = Depends(current_user), saved: Optional[str] = None):
    s = load_settings()
    key = s["openai_api_key"]
    return templates.TemplateResponse(request, "settings.html", {
        "user": user, "s": s, "saved": saved,
        "masked_key": (key[:7] + "…" + key[-4:]) if len(key) > 12 else ("impostata" if key else ""),
        "claude_found": claude_cli.claude_path(),
        "codex_found": images.codex_path(),
    })


@router.post("/settings")
def save_settings_form(
    user: dict = Depends(current_user),
    openai_mode: str = Form("manual"),
    openai_api_key: str = Form(""),
    remove_key: Optional[str] = Form(None),
    openai_image_model: str = Form("gpt-image-2"),
    codex_bin: str = Form("codex"),
    claude_bin: str = Form("claude"),
    claude_model: str = Form(""),
    max_auto_retries: int = Form(2),
):
    changes = {
        "openai_mode": openai_mode if openai_mode in ("codex", "api", "manual") else "codex",
        "codex_bin": codex_bin.strip() or "codex",
        "openai_image_model": openai_image_model.strip() or "gpt-image-2",
        "claude_bin": claude_bin.strip() or "claude",
        "claude_model": claude_model.strip(),
        "max_auto_retries": max(0, min(5, max_auto_retries)),
    }
    if remove_key:
        changes["openai_api_key"] = ""
    elif openai_api_key.strip():
        changes["openai_api_key"] = openai_api_key.strip()
    save_settings(changes)
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.post("/settings/password", response_class=HTMLResponse)
def change_password(request: Request, user: dict = Depends(current_user),
                    current: str = Form(...), new: str = Form(...), new2: str = Form(...)):
    row = one("SELECT * FROM users WHERE id = ?", user["id"])
    if not bcrypt.checkpw(current.encode(), row["password_hash"].encode()):
        return RedirectResponse("/settings?saved=pw_wrong", status_code=303)
    if len(new) < 10 or new != new2:
        return RedirectResponse("/settings?saved=pw_invalid", status_code=303)
    execute("UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?", _hash(new), user["id"])
    request.session.update({"v": row["session_version"] + 1})
    return RedirectResponse("/settings?saved=pw_ok", status_code=303)


@router.get("/api/ping")
def ping():
    """Segno di vita delle schede aperte (vedi lifecycle.py)."""
    return {"ok": True, "busy": lifecycle.busy()}


@router.post("/api/shutdown")
def shutdown(user: dict = Depends(current_user)):
    lifecycle.request_stop()
    return {"ok": True}


@router.post("/api/settings/check-claude")
def check_claude(user: dict = Depends(current_user)):
    ok, message = claude_cli.check()
    return {"ok": ok, "message": message}


@router.post("/api/settings/check-openai")
def check_openai(user: dict = Depends(current_user)):
    s = load_settings()
    if s["openai_mode"] == "codex":
        ok, message = images.check_codex()
        return {"ok": ok, "message": message}
    if s["openai_mode"] == "manual":
        return {"ok": True, "message": "Modalità manuale: nessun collegamento da verificare."}
    if not s["openai_api_key"]:
        return {"ok": False, "message": "Nessuna chiave API impostata."}
    try:
        from openai import OpenAI
        OpenAI(api_key=s["openai_api_key"]).models.list()
        return {"ok": True, "message": "Chiave valida."}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": str(e)[:300]}

