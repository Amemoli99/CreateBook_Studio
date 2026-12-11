"""Accesso: primo avvio, login, logout."""
import time

import bcrypt

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..web import templates

from ..db import execute, one

router = APIRouter()


_attempts: dict[str, list[float]] = {}


def _too_many(key: str, limit: int = 10, window: int = 900) -> bool:
    now = time.time()
    hits = [t for t in _attempts.get(key, []) if now - t < window]
    _attempts[key] = hits + [now]
    return len(hits) >= limit


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


_DUMMY = _hash("password-fittizia")


def _has_users() -> bool:
    return bool(one("SELECT 1 AS x FROM users LIMIT 1"))


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if not _has_users():
        return RedirectResponse("/setup", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login", response_class=HTMLResponse)
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    ip = request.client.host if request.client else "local"
    if _too_many(f"ip:{ip}") or _too_many(f"user:{username.lower()}"):
        return templates.TemplateResponse(request, "login.html", {"error": "Troppi tentativi. Riprova tra 15 minuti."}, status_code=429)
    user = one("SELECT * FROM users WHERE username = ?", username.strip())
    ok = bcrypt.checkpw(password.encode(), (user["password_hash"] if user else _DUMMY).encode())
    if not user or not ok:
        return templates.TemplateResponse(request, "login.html", {"error": "Credenziali non valide."}, status_code=401)
    request.session.clear()
    request.session.update({"uid": user["id"], "v": user["session_version"]})
    return RedirectResponse("/", status_code=303)


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request):
    if _has_users():
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "setup.html", {"error": None})


@router.post("/setup", response_class=HTMLResponse)
def setup(request: Request, username: str = Form(...), password: str = Form(...), password2: str = Form(...)):
    if _has_users():
        return RedirectResponse("/login", status_code=303)
    error = None
    if len(username.strip()) < 3:
        error = "Lo username deve avere almeno 3 caratteri."
    elif len(password) < 10:
        error = "La password deve avere almeno 10 caratteri."
    elif password != password2:
        error = "Le password non coincidono."
    if error:
        return templates.TemplateResponse(request, "setup.html", {"error": error}, status_code=400)
    execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", username.strip(), _hash(password))
    return RedirectResponse("/login", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

