"""Elementi comuni alle schede: template, utente collegato, controlli di proprietà, risposte."""
from pathlib import Path

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

from .db import execute, one, owned_book, owned_page

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE / "templates")


def recent_books(user_id: int, limit: int = 8) -> list[dict]:
    """Libri più recenti per il menu laterale."""
    from . import book_settings
    from .db import all_rows
    rows = all_rows("SELECT id, title, publishing FROM books WHERE user_id = ? ORDER BY created_at DESC LIMIT ?", user_id, limit)
    for r in rows:
        r["status"] = book_settings.publishing(r)["status"]
        r["status_label"] = book_settings.STATUSES[r["status"]]
    return rows


templates.env.globals["recent_books"] = recent_books

MAX_UPLOAD = 25 * 1024 * 1024


def current_user() -> dict:
    """L'app gira solo su questo computer e non ha login: tutto appartiene al proprietario locale.
    Se esiste già un account (versioni precedenti con login) si usa quello, così i libri restano."""
    user = one("SELECT id, username FROM users ORDER BY id LIMIT 1")
    if not user:
        execute("INSERT INTO users (username, password_hash) VALUES ('locale', '')")
        user = one("SELECT id, username FROM users ORDER BY id LIMIT 1")
    return user


def book_tab(request: Request, user: dict, book: dict, tab: str, template: str, **context):
    """Pagina di una fase del libro: menu laterale e intestazione comuni, contenuto specifico."""
    from . import book_settings, navigation
    status = book_settings.publishing(book)["status"]
    return templates.TemplateResponse(request, template, {
        "user": user, "book": book, "tab": tab,
        "phases": navigation.sidebar(book, tab),
        "book_status": status,
        "status_label": book_settings.STATUSES[status],
        **context,
    })


def error(message: str, status: int = 400):
    return JSONResponse({"error": message}, status_code=status)


def book_or_404(book_id: str, user: dict) -> dict:
    book = owned_book(book_id, user["id"])
    if not book:
        raise HTTPException(404, "Libro non trovato.")
    return book


def page_or_404(page_id: str, user: dict) -> dict:
    page = owned_page(page_id, user["id"])
    if not page:
        raise HTTPException(404, "Pagina non trovata.")
    return page


async def read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Immagine troppo grande (max 25 MB).")
    if not data[:12].startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8")):
        raise HTTPException(415, "Carica un'immagine PNG, JPG o WEBP.")
    return data


def pdf_response(data: bytes, filename: str, inline: bool = False) -> Response:
    disposition = "inline" if inline else "attachment"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"',
                             "Cache-Control": "no-store"})

