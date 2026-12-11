"""Elementi comuni alle schede: template, utente collegato, controlli di proprietà, risposte."""
from pathlib import Path

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

from .db import one, owned_book, owned_page

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE / "templates")

MAX_UPLOAD = 25 * 1024 * 1024


class NotLoggedIn(Exception):
    pass


def current_user(request: Request) -> dict:
    uid, version = request.session.get("uid"), request.session.get("v")
    user = one("SELECT id, username, session_version FROM users WHERE id = ?", uid) if uid else None
    if not user or user["session_version"] != version:
        raise NotLoggedIn()
    return user


TABS = [
    ("production", "Produzione", ""),
    ("postproduction", "Post-produzione", "/post-produzione"),
    ("publishing", "Amazon", "/amazon"),
]


def book_tab(request: Request, user: dict, book: dict, tab: str, template: str, **context):
    """Pagina di una scheda del libro: intestazione e schede comuni, contenuto specifico."""
    from . import book_settings
    return templates.TemplateResponse(request, template, {
        "user": user, "book": book, "tab": tab, "tabs": TABS,
        "book_status": book_settings.publishing(book)["status"],
        "status_label": book_settings.STATUSES[book_settings.publishing(book)["status"]],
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

