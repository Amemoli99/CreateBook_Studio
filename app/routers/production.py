"""Scheda Produzione: pannelli Claude/OpenAI, generazione e scelta delle pagine."""
import threading
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..web import book_or_404, current_user, error, page_or_404, read_upload, templates

from .. import ai, images, kdp, worker
from ..config import load_settings
from ..db import (BUSY, all_rows, book_pages, db, events_after, execute, in_print, log, owned_book,
                  parse_json, update_page)

router = APIRouter()


@router.get("/books/{book_id}", response_class=HTMLResponse)
def workspace(request: Request, book_id: str, user: dict = Depends(current_user)):
    book = owned_book(book_id, user["id"])
    if not book:
        raise HTTPException(404)
    return templates.TemplateResponse(request, "workspace.html", {"user": user, "book": book, "settings": load_settings()})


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


@router.get("/api/books/{book_id}/state")
def book_state(book_id: str, after: int = 0, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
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


class GenerateBody(BaseModel):
    page_ids: Optional[list[str]] = None


@router.post("/api/books/{book_id}/generate")
def generate(book_id: str, body: GenerateBody, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    try:
        return {"message": worker.start_book(book_id, user["id"], body.page_ids)}
    except Exception as e:  # noqa: BLE001
        return error(str(e), 502)


@router.post("/api/books/{book_id}/stop")
def stop(book_id: str, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    worker.stop(book_id)
    with db() as c:
        c.execute("UPDATE pages SET status = 'todo' WHERE book_id = ? AND status = 'waiting'", (book_id,))
        c.execute("UPDATE books SET cover_waiting = 0 WHERE id = ?", (book_id,))
    log(book_id, "claude", "system", "Richieste annullate: le pagine in corso terminano, le altre restano da fare.")
    return {"ok": True}


@router.post("/api/books/{book_id}/cover")
def cover(book_id: str, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    return {"message": worker.request_cover(book_id, user["id"])}


@router.post("/api/books/{book_id}/cover/upload")
async def cover_upload(book_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    data = await read_upload(file)
    try:
        worker.receive_cover(book_id, data)
    except Exception as e:  # noqa: BLE001
        return error(f"Immagine non valida: {e}")
    return {"ok": True}


@router.post("/api/books/{book_id}/listing")
def listing(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    titles = [p["title"] for p in pages if in_print(p)] or [p["title"] for p in pages]
    log(book_id, "claude", "claude", "Scrivo la scheda Amazon…")
    try:
        result = ai.write_listing(book, titles)
    except Exception as e:  # noqa: BLE001
        log(book_id, "claude", "system", f"Scheda Amazon non riuscita: {e}")
        return error(str(e), 502)
    execute("UPDATE books SET listing = ? WHERE id = ?", result.model_dump_json(), book_id)
    log(book_id, "claude", "claude", "Scheda Amazon pronta: la trovi in fondo alla pagina.")
    return result.model_dump()


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/api/books/{book_id}/chat")
def chat(book_id: str, body: Chat, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    history = [e for e in all_rows(
        "SELECT who, text FROM events WHERE book_id = ? AND panel = 'claude' ORDER BY id DESC LIMIT 12", book_id)][::-1]
    log(book_id, "claude", "user", body.message)
    try:
        reply = ai.chat(book, pages, history, body.message)
    except Exception as e:  # noqa: BLE001
        log(book_id, "claude", "system", f"Errore: {e}")
        return error(str(e), 502)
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


class NewPage(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    scene: str = Field(min_length=3, max_length=2000)


@router.post("/api/books/{book_id}/pages")
def add_page(book_id: str, body: NewPage, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    count = len(book_pages(book_id))
    execute("INSERT INTO pages (id, book_id, position, title, scene) VALUES (?, ?, ?, ?, ?)",
            str(uuid.uuid4()), book_id, count + 1, body.title.strip(), body.scene.strip())
    return {"ok": True}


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


@router.patch("/api/pages/{page_id}")
def patch_page(page_id: str, body: PagePatch, user: dict = Depends(current_user)):
    page = page_or_404(page_id, user)
    fields = {k: v.strip() for k, v in {"title": body.title, "scene": body.scene}.items() if v}
    update_page(page_id, **fields)
    if body.in_book is not None:
        _set_in_book(page, body.in_book)
    return {"ok": True}


@router.post("/api/pages/{page_id}/discard")
def discard(page_id: str, user: dict = Depends(current_user)):
    page = page_or_404(page_id, user)
    if page["status"] in BUSY:
        return error("Questa pagina è in lavorazione: aspetta che finisca.")
    if not page["file"]:
        return error("Questa pagina non ha un'immagine.")
    worker.discard_image(page_id)
    return {"ok": True}


class Bulk(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)
    action: str


@router.post("/api/books/{book_id}/bulk")
def bulk(book_id: str, body: Bulk, user: dict = Depends(current_user)):
    """Azioni su più pagine: include | exclude | discard | delete."""
    book_or_404(book_id, user)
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
            return error("Azione non valida.")
        done += 1
    if body.action == "delete":
        _renumber(book_id)
    names = {"include": "messe nel libro", "exclude": "tolte dal libro", "discard": "con immagine scartata", "delete": "eliminate"}
    log(book_id, "claude", "system", f"{done} pagine {names[body.action]}." + (f" {skipped} saltate." if skipped else ""))
    return {"done": done, "skipped": skipped}


@router.delete("/api/pages/{page_id}")
def delete_page(page_id: str, user: dict = Depends(current_user)):
    page = page_or_404(page_id, user)
    execute("DELETE FROM pages WHERE id = ?", page_id)
    images.delete(page["file"])
    _renumber(page["book_id"])
    return {"ok": True}


@router.post("/api/pages/{page_id}/regenerate")
def regenerate(page_id: str, user: dict = Depends(current_user)):
    page = page_or_404(page_id, user)
    if page["status"] in ("generating", "reviewing"):
        return error("Questa pagina è già in lavorazione.")
    update_page(page_id, status="todo")
    return {"message": worker.start_book(page["book_id"], user["id"], [page_id])}


@router.post("/api/pages/{page_id}/upload")
async def upload_page(page_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    page = page_or_404(page_id, user)
    data = await read_upload(file)

    def process():
        try:
            worker.receive_image(page_id, data, user["id"])
        except Exception as e:  # noqa: BLE001
            update_page(page_id, status="todo")
            log(page["book_id"], "openai", "system", f"Immagine non valida: {e}")
        worker.next_manual_request(page["book_id"], user["id"])

    threading.Thread(target=process, daemon=True).start()
    return {"ok": True}

