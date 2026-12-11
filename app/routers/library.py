"""Libreria: elenco dei libri, creazione con Claude, modifica dei dati, eliminazione."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..web import book_or_404, current_user, error, templates

from .. import ai, book_settings, images, postpro, worker
from ..config import load_settings
from ..db import all_rows, book_pages, db, execute, log

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home(request: Request, user: dict = Depends(current_user)):
    books = all_rows(
        """SELECT b.*, (SELECT COUNT(*) FROM pages p WHERE p.book_id = b.id) AS total,
                  (SELECT COUNT(*) FROM pages p WHERE p.book_id = b.id AND p.in_book = 1 AND p.file IS NOT NULL) AS done
           FROM books b WHERE user_id = ? ORDER BY created_at DESC""",
        user["id"],
    )
    for b in books:
        status = book_settings.publishing(b)["status"]
        b["status"], b["status_label"] = status, book_settings.STATUSES[status]
    return templates.TemplateResponse(request, "books.html", {
        "user": user, "books": books, "ages": ai.AGES, "languages": ai.LANGUAGES, "settings": load_settings(),
    })


class NewBook(BaseModel):
    theme: str = Field(min_length=3, max_length=300)
    age: str
    language: str
    pages: int = Field(ge=10, le=80)
    notes: str = Field("", max_length=1000)
    author: str = Field("", max_length=100)


@router.post("/api/books")
def create_book(body: NewBook, user: dict = Depends(current_user)):
    if body.age not in ai.AGES or body.language not in ai.LANGUAGES:
        return error("Età o lingua non valida.")
    try:
        plan = ai.plan_book(body.theme.strip(), body.age, body.language, body.pages, body.notes.strip())
    except Exception as e:  # noqa: BLE001
        return error(str(e), 502)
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


class BookPatch(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    subtitle: Optional[str] = Field(None, max_length=300)
    author: Optional[str] = Field(None, max_length=100)
    style_rules: Optional[str] = Field(None, max_length=2000)
    cover_scene: Optional[str] = Field(None, max_length=2000)


@router.patch("/api/books/{book_id}")
def patch_book(book_id: str, body: BookPatch, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    for field, value in body.model_dump(exclude_none=True).items():
        execute(f"UPDATE books SET {field} = ? WHERE id = ?", value.strip(), book_id)
    return {"ok": True}


@router.delete("/api/books/{book_id}")
def delete_book(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    worker.stop(book_id)
    pages = book_pages(book_id)
    execute("DELETE FROM books WHERE id = ?", book_id)
    images.delete(book["cover_file"])
    for p in pages:
        postpro.delete_files(p)
    return {"ok": True}

