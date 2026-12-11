"""Coloring Book Studio: app web locale per creare libri da colorare da pubblicare su Amazon KDP."""
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import bcrypt
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from urllib.parse import urlparse

from . import ai, claude_cli, images, kdp, lifecycle, worker
from .config import IMAGES_DIR, load_settings, save_settings, session_secret
from .db import (BUSY, all_rows, book_pages, db, events_after, execute, in_print, init_db, log, one, owned_book,
                 owned_page, parse_json, update_page)

BASE = Path(__file__).resolve().parent
init_db()

app = FastAPI(title="Coloring Book Studio", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret(),
    session_cookie="studio_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
    https_only=False,  # l'app gira in locale su http://127.0.0.1
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")

MAX_UPLOAD = 25 * 1024 * 1024


# --- Sicurezza -----------------------------------------------------------------------------

@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    if path == "/api/bye":
        # Ultimo messaggio di una scheda che si chiude (navigator.sendBeacon non può mettere header):
        # accettato solo se arriva da una pagina dell'app stessa.
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        if urlparse(origin).hostname in ("127.0.0.1", "localhost"):
            lifecycle.bye()
        return Response(status_code=204)
    # Le API che modificano dati accettano solo richieste fatte dalla nostra pagina (anti-CSRF).
    if path.startswith("/api/") and request.method != "GET":
        if request.headers.get("x-requested-with") != "studio":
            return JSONResponse({"error": "Richiesta non consentita."}, status_code=403)
    if not path.startswith("/static/"):
        lifecycle.seen()
    long_request = path.startswith("/api/") and request.method != "GET"
    if long_request:
        lifecycle.begin_request()
    try:
        response = await call_next(request)
    finally:
        if long_request:
            lifecycle.end_request()
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


class NotLoggedIn(Exception):
    pass


@app.exception_handler(NotLoggedIn)
async def not_logged_in(request: Request, _exc: NotLoggedIn):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": "Sessione scaduta, rientra."}, status_code=401)
    return RedirectResponse("/login", status_code=303)


def current_user(request: Request) -> dict:
    uid, version = request.session.get("uid"), request.session.get("v")
    user = one("SELECT id, username, session_version FROM users WHERE id = ?", uid) if uid else None
    if not user or user["session_version"] != version:
        raise NotLoggedIn()
    return user


_attempts: dict[str, list[float]] = {}


def _too_many(key: str, limit: int = 10, window: int = 900) -> bool:
    now = time.time()
    hits = [t for t in _attempts.get(key, []) if now - t < window]
    _attempts[key] = hits + [now]
    return len(hits) >= limit


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()


_DUMMY = _hash("password-fittizia")


def _error(message: str, status: int = 400):
    return JSONResponse({"error": message}, status_code=status)


# --- Login e primo avvio ----------------------------------------------------------------------

def _has_users() -> bool:
    return bool(one("SELECT 1 AS x FROM users LIMIT 1"))


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if not _has_users():
        return RedirectResponse("/setup", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login", response_class=HTMLResponse)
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


@app.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request):
    if _has_users():
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "setup.html", {"error": None})


@app.post("/setup", response_class=HTMLResponse)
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


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# --- Pagine HTML ------------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request, user: dict = Depends(current_user)):
    books = all_rows(
        """SELECT b.*, (SELECT COUNT(*) FROM pages p WHERE p.book_id = b.id) AS total,
                  (SELECT COUNT(*) FROM pages p WHERE p.book_id = b.id AND p.in_book = 1 AND p.file IS NOT NULL) AS done
           FROM books b WHERE user_id = ? ORDER BY created_at DESC""",
        user["id"],
    )
    return templates.TemplateResponse(request, "books.html", {
        "user": user, "books": books, "ages": ai.AGES, "languages": ai.LANGUAGES, "settings": load_settings(),
    })


@app.get("/books/{book_id}", response_class=HTMLResponse)
def workspace(request: Request, book_id: str, user: dict = Depends(current_user)):
    book = owned_book(book_id, user["id"])
    if not book:
        raise HTTPException(404)
    return templates.TemplateResponse(request, "workspace.html", {"user": user, "book": book, "settings": load_settings()})


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, user: dict = Depends(current_user), saved: Optional[str] = None):
    s = load_settings()
    key = s["openai_api_key"]
    return templates.TemplateResponse(request, "settings.html", {
        "user": user, "s": s, "saved": saved,
        "masked_key": (key[:7] + "…" + key[-4:]) if len(key) > 12 else ("impostata" if key else ""),
        "claude_found": claude_cli.claude_path(),
        "codex_found": images.codex_path(),
    })


@app.post("/settings")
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


@app.post("/settings/password", response_class=HTMLResponse)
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


@app.get("/api/ping")
def ping():
    """Segno di vita delle schede aperte (vedi lifecycle.py)."""
    return {"ok": True, "busy": lifecycle.busy()}


@app.post("/api/shutdown")
def shutdown(user: dict = Depends(current_user)):
    lifecycle.request_stop()
    return {"ok": True}


@app.post("/api/settings/check-claude")
def check_claude(user: dict = Depends(current_user)):
    ok, message = claude_cli.check()
    return {"ok": ok, "message": message}


@app.post("/api/settings/check-openai")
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


# --- Libri ------------------------------------------------------------------------------------

class NewBook(BaseModel):
    theme: str = Field(min_length=3, max_length=300)
    age: str
    language: str
    pages: int = Field(ge=10, le=80)
    notes: str = Field("", max_length=1000)
    author: str = Field("", max_length=100)


@app.post("/api/books")
def create_book(body: NewBook, user: dict = Depends(current_user)):
    if body.age not in ai.AGES or body.language not in ai.LANGUAGES:
        return _error("Età o lingua non valida.")
    try:
        plan = ai.plan_book(body.theme.strip(), body.age, body.language, body.pages, body.notes.strip())
    except Exception as e:  # noqa: BLE001
        return _error(str(e), 502)
    book_id = str(uuid.uuid4())
    with db() as c:
        c.execute(
            """INSERT INTO books (id, user_id, theme, age, language, notes, title, subtitle, author, style_rules, cover_scene)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (book_id, user["id"], body.theme.strip(), body.age, body.language, body.notes.strip(),
             plan.title, plan.subtitle, body.author.strip(), plan.style_rules, plan.cover_scene),
        )
        for i, p in enumerate(plan.pages, start=1):
            c.execute("INSERT INTO pages (id, book_id, position, title, scene) VALUES (?, ?, ?, ?, ?)",
                      (str(uuid.uuid4()), book_id, i, p.title, p.scene))
    log(book_id, "claude", "user", f"Crea un libro da colorare: {body.theme} ({body.age}, {body.language}, {body.pages} pagine)")
    log(book_id, "claude", "claude",
        f"Ecco il piano: «{plan.title}» — {plan.subtitle}. Ho preparato {len(plan.pages)} scene. "
        "Controllale a destra, chiedimi modifiche qui sotto, poi premi «Genera pagine».")
    return {"id": book_id}


def _book_or_404(book_id: str, user: dict) -> dict:
    book = owned_book(book_id, user["id"])
    if not book:
        raise HTTPException(404, "Libro non trovato.")
    return book


def _pending(book: dict, pages: list[dict]) -> Optional[dict]:
    """La richiesta in attesa nel pannello OpenAI (modalità manuale)."""
    waiting = next((p for p in pages if p["status"] == "waiting"), None)
    if waiting:
        return {"kind": "page", "id": waiting["id"], "label": f"Pagina {waiting['position']} — {waiting['title']}",
                "prompt": images.page_prompt(waiting["scene"], book["style_rules"], book["age"])}
    if book["cover_waiting"]:
        return {"kind": "cover", "id": book["id"], "label": "Copertina a colori",
                "prompt": images.cover_prompt(book["cover_scene"], book["style_rules"], book["age"])}
    return None


@app.get("/api/books/{book_id}/state")
def book_state(book_id: str, after: int = 0, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    pages = book_pages(book_id)
    drawings = sum(1 for p in pages if in_print(p))
    return {
        "book": {**book, "listing": parse_json(book["listing"])},
        "pages": [{**p, "review": parse_json(p["review"]), "in_print": in_print(p)} for p in pages],
        "events": events_after(book_id, after),
        "running": worker.is_running(book_id),
        "mode": load_settings()["openai_mode"],
        "pending": _pending(book, pages),
        "print": {"drawings": drawings, "pages": kdp.interior_page_count(drawings), "min_pages": kdp.KDP_MIN_PAGES},
    }


class BookPatch(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    subtitle: Optional[str] = Field(None, max_length=300)
    author: Optional[str] = Field(None, max_length=100)
    style_rules: Optional[str] = Field(None, max_length=2000)
    cover_scene: Optional[str] = Field(None, max_length=2000)


@app.patch("/api/books/{book_id}")
def patch_book(book_id: str, body: BookPatch, user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    for field, value in body.model_dump(exclude_none=True).items():
        execute(f"UPDATE books SET {field} = ? WHERE id = ?", value.strip(), book_id)
    return {"ok": True}


@app.delete("/api/books/{book_id}")
def delete_book(book_id: str, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    worker.stop(book_id)
    pages = book_pages(book_id)
    execute("DELETE FROM books WHERE id = ?", book_id)
    images.delete(book["cover_file"])
    for p in pages:
        images.delete(p["file"])
    return {"ok": True}


class GenerateBody(BaseModel):
    page_ids: Optional[list[str]] = None


@app.post("/api/books/{book_id}/generate")
def generate(book_id: str, body: GenerateBody, user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    try:
        return {"message": worker.start_book(book_id, user["id"], body.page_ids)}
    except Exception as e:  # noqa: BLE001
        return _error(str(e), 502)


@app.post("/api/books/{book_id}/stop")
def stop(book_id: str, user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    worker.stop(book_id)
    with db() as c:
        c.execute("UPDATE pages SET status = 'todo' WHERE book_id = ? AND status = 'waiting'", (book_id,))
        c.execute("UPDATE books SET cover_waiting = 0 WHERE id = ?", (book_id,))
    log(book_id, "claude", "system", "Richieste annullate: le pagine in corso terminano, le altre restano da fare.")
    return {"ok": True}


@app.post("/api/books/{book_id}/cover")
def cover(book_id: str, user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    return {"message": worker.request_cover(book_id, user["id"])}


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Immagine troppo grande (max 25 MB).")
    if not data[:12].startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8")):
        raise HTTPException(415, "Carica un'immagine PNG, JPG o WEBP.")
    return data


@app.post("/api/books/{book_id}/cover/upload")
async def cover_upload(book_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    data = await _read_upload(file)
    try:
        worker.receive_cover(book_id, data)
    except Exception as e:  # noqa: BLE001
        return _error(f"Immagine non valida: {e}")
    return {"ok": True}


@app.post("/api/books/{book_id}/listing")
def listing(book_id: str, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    pages = book_pages(book_id)
    titles = [p["title"] for p in pages if in_print(p)] or [p["title"] for p in pages]
    log(book_id, "claude", "claude", "Scrivo la scheda Amazon…")
    try:
        result = ai.write_listing(book, titles)
    except Exception as e:  # noqa: BLE001
        log(book_id, "claude", "system", f"Scheda Amazon non riuscita: {e}")
        return _error(str(e), 502)
    execute("UPDATE books SET listing = ? WHERE id = ?", result.model_dump_json(), book_id)
    log(book_id, "claude", "claude", "Scheda Amazon pronta: la trovi in fondo alla pagina.")
    return result.model_dump()


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@app.post("/api/books/{book_id}/chat")
def chat(book_id: str, body: Chat, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    pages = book_pages(book_id)
    history = [e for e in all_rows(
        "SELECT who, text FROM events WHERE book_id = ? AND panel = 'claude' ORDER BY id DESC LIMIT 12", book_id)][::-1]
    log(book_id, "claude", "user", body.message)
    try:
        reply = ai.chat(book, pages, history, body.message)
    except Exception as e:  # noqa: BLE001
        log(book_id, "claude", "system", f"Errore: {e}")
        return _error(str(e), 502)
    log(book_id, "claude", "claude", reply.reply)
    _apply_actions(book_id, user, reply.actions)
    return {"ok": True}


def _renumber(book_id: str) -> None:
    for i, p in enumerate(book_pages(book_id), start=1):
        if p["position"] != i:
            update_page(p["id"], position=i)


def _apply_actions(book_id: str, user: dict, actions: list[ai.Action]) -> None:
    to_generate: list[str] = []
    for a in actions:
        pages = {p["position"]: p for p in book_pages(book_id)}
        page = pages.get(a.page) if a.page else None
        if a.type == "edit_page" and page:
            update_page(page["id"], **{k: v for k, v in {"title": a.title, "scene": a.scene}.items() if v})
            log(book_id, "claude", "system", f"Pagina {page['position']} modificata.")
        elif a.type == "regenerate_page" and page:
            update_page(page["id"], status="todo")
            to_generate.append(page["id"])
        elif a.type == "add_page" and a.scene:
            pid = str(uuid.uuid4())
            execute("INSERT INTO pages (id, book_id, position, title, scene) VALUES (?, ?, ?, ?, ?)",
                    pid, book_id, len(pages) + 1, a.title or "Nuova pagina", a.scene)
            log(book_id, "claude", "system", f"Aggiunta la pagina {len(pages) + 1}.")
        elif a.type == "delete_page" and page:
            execute("DELETE FROM pages WHERE id = ?", page["id"])
            images.delete(page["file"])
            _renumber(book_id)
            log(book_id, "claude", "system", f"Pagina {page['position']} eliminata.")
        elif a.type == "update_book" and a.field and a.value:
            execute(f"UPDATE books SET {a.field} = ? WHERE id = ?", a.value, book_id)
            log(book_id, "claude", "system", f"Aggiornato: {a.field}.")
        elif a.type == "generate_all":
            to_generate = []
            log(book_id, "claude", "system", worker.start_book(book_id, user["id"]))
        elif a.type in ("include_page", "exclude_page") and page:
            if a.type == "include_page" and (not page["file"] or page["status"] in BUSY):
                log(book_id, "claude", "system", f"La pagina {page['position']} non ha un'immagine pronta.")
            else:
                update_page(page["id"], in_book=int(a.type == "include_page"))
                log(book_id, "claude", "system",
                    f"Pagina {page['position']} {'messa nel' if a.type == 'include_page' else 'tolta dal'} libro.")
        elif a.type == "discard_image" and page and page["file"] and page["status"] not in BUSY:
            worker.discard_image(page["id"], who="claude")
        elif a.type == "make_cover":
            log(book_id, "claude", "system", worker.request_cover(book_id, user["id"]))
        elif a.type == "write_listing":
            threading.Thread(target=listing, args=(book_id, user), daemon=True).start()
    if to_generate:
        log(book_id, "claude", "system", worker.start_book(book_id, user["id"], to_generate))


# --- Pagine -----------------------------------------------------------------------------------

class NewPage(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    scene: str = Field(min_length=3, max_length=2000)


@app.post("/api/books/{book_id}/pages")
def add_page(book_id: str, body: NewPage, user: dict = Depends(current_user)):
    _book_or_404(book_id, user)
    count = len(book_pages(book_id))
    execute("INSERT INTO pages (id, book_id, position, title, scene) VALUES (?, ?, ?, ?, ?)",
            str(uuid.uuid4()), book_id, count + 1, body.title.strip(), body.scene.strip())
    return {"ok": True}


def _page_or_404(page_id: str, user: dict) -> dict:
    page = owned_page(page_id, user["id"])
    if not page:
        raise HTTPException(404, "Pagina non trovata.")
    return page


class PagePatch(BaseModel):
    title: Optional[str] = Field(None, max_length=100)
    scene: Optional[str] = Field(None, max_length=2000)
    in_book: Optional[bool] = None


def _set_in_book(page: dict, value: bool) -> None:
    if value and not page["file"]:
        raise HTTPException(400, f"La pagina {page['position']} non ha ancora un'immagine.")
    if value and page["status"] in BUSY:
        raise HTTPException(400, f"La pagina {page['position']} è ancora in lavorazione.")
    update_page(page["id"], in_book=int(value))


@app.patch("/api/pages/{page_id}")
def patch_page(page_id: str, body: PagePatch, user: dict = Depends(current_user)):
    page = _page_or_404(page_id, user)
    fields = {k: v.strip() for k, v in {"title": body.title, "scene": body.scene}.items() if v}
    update_page(page_id, **fields)
    if body.in_book is not None:
        _set_in_book(page, body.in_book)
    return {"ok": True}


@app.post("/api/pages/{page_id}/discard")
def discard(page_id: str, user: dict = Depends(current_user)):
    page = _page_or_404(page_id, user)
    if page["status"] in BUSY:
        return _error("Questa pagina è in lavorazione: aspetta che finisca.")
    if not page["file"]:
        return _error("Questa pagina non ha un'immagine.")
    worker.discard_image(page_id)
    return {"ok": True}


class Bulk(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)
    action: str


@app.post("/api/books/{book_id}/bulk")
def bulk(book_id: str, body: Bulk, user: dict = Depends(current_user)):
    """Azioni su più pagine: include | exclude | discard | delete."""
    _book_or_404(book_id, user)
    pages = [p for p in book_pages(book_id) if p["id"] in set(body.ids)]
    done, skipped = 0, 0
    for p in pages:
        if p["status"] in BUSY:
            skipped += 1
            continue
        if body.action == "include":
            if not p["file"]:
                skipped += 1
                continue
            update_page(p["id"], in_book=1)
        elif body.action == "exclude":
            update_page(p["id"], in_book=0)
        elif body.action == "discard":
            if not p["file"]:
                skipped += 1
                continue
            worker.discard_image(p["id"])
        elif body.action == "delete":
            execute("DELETE FROM pages WHERE id = ?", p["id"])
            images.delete(p["file"])
        else:
            return _error("Azione non valida.")
        done += 1
    if body.action == "delete":
        _renumber(book_id)
    names = {"include": "messe nel libro", "exclude": "tolte dal libro", "discard": "con immagine scartata", "delete": "eliminate"}
    log(book_id, "claude", "system", f"{done} pagine {names[body.action]}." + (f" {skipped} saltate." if skipped else ""))
    return {"done": done, "skipped": skipped}


@app.delete("/api/pages/{page_id}")
def delete_page(page_id: str, user: dict = Depends(current_user)):
    page = _page_or_404(page_id, user)
    execute("DELETE FROM pages WHERE id = ?", page_id)
    images.delete(page["file"])
    _renumber(page["book_id"])
    return {"ok": True}


@app.post("/api/pages/{page_id}/regenerate")
def regenerate(page_id: str, user: dict = Depends(current_user)):
    page = _page_or_404(page_id, user)
    if page["status"] in ("generating", "reviewing"):
        return _error("Questa pagina è già in lavorazione.")
    update_page(page_id, status="todo")
    return {"message": worker.start_book(page["book_id"], user["id"], [page_id])}


@app.post("/api/pages/{page_id}/upload")
async def upload_page(page_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    page = _page_or_404(page_id, user)
    data = await _read_upload(file)

    def process():
        try:
            worker.receive_image(page_id, data, user["id"])
        except Exception as e:  # noqa: BLE001
            update_page(page_id, status="todo")
            log(page["book_id"], "openai", "system", f"Immagine non valida: {e}")
        worker.next_manual_request(page["book_id"], user["id"])

    threading.Thread(target=process, daemon=True).start()
    return {"ok": True}


# --- File -------------------------------------------------------------------------------------

@app.get("/images/{name}")
def image(name: str, user: dict = Depends(current_user)):
    name = Path(name).name
    owner = one(
        """SELECT b.user_id FROM pages p JOIN books b ON b.id = p.book_id WHERE p.file = ?
           UNION SELECT user_id FROM books WHERE cover_file = ?
           UNION SELECT b.user_id FROM events e JOIN books b ON b.id = e.book_id WHERE e.image = ?""",
        name, name, name,
    )
    path = IMAGES_DIR / name
    if not owner or owner["user_id"] != user["id"] or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


def _pdf(data: bytes, filename: str) -> Response:
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/books/{book_id}/interior.pdf")
def interior_pdf(book_id: str, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    pages = book_pages(book_id)
    drawings = sum(1 for p in pages if in_print(p))
    if kdp.interior_page_count(drawings) < kdp.KDP_MIN_PAGES:
        raise HTTPException(400, f"Servono almeno {(kdp.KDP_MIN_PAGES - 4) // 2} disegni nel libro per KDP.")
    return _pdf(kdp.build_interior(book, pages), f"interni-{book_id[:8]}.pdf")


@app.get("/books/{book_id}/cover.pdf")
def cover_pdf(book_id: str, user: dict = Depends(current_user)):
    book = _book_or_404(book_id, user)
    if not book["cover_file"]:
        raise HTTPException(400, "Genera prima la copertina.")
    drawings = sum(1 for p in book_pages(book_id) if in_print(p))
    listing_data = parse_json(book["listing"])
    back = kdp.strip_html(listing_data["description"]) if listing_data else book["subtitle"]
    return _pdf(kdp.build_cover(book, kdp.interior_page_count(drawings), back), f"copertina-{book_id[:8]}.pdf")
