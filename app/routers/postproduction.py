"""Scheda Post-produzione: ordine e ritocco delle pagine, formato, pagine extra, copertina, controllo pre-stampa."""
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from .. import book_settings, kdp, postpro, preflight
from ..db import BUSY, book_pages, log, parse_json, update_page
from ..web import book_or_404, book_tab, current_user, error, page_or_404

router = APIRouter()


@router.get("/books/{book_id}/post-produzione", response_class=HTMLResponse)
def postproduction_page(request: Request, book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    return book_tab(request, user, book, "postproduction", "book/postproduction.html",
                    trims=book_settings.TRIMS, edits_default=postpro.EDITS_DEFAULT)


@router.get("/api/books/{book_id}/post")
def post_state(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    count = kdp.interior_page_count(book, pages)
    return {
        "pages": [{"id": p["id"], "position": p["position"], "title": p["title"], "file": p["file"],
                   "original": p["original_file"] or p["file"],
                   "in_book": bool(p["in_book"]), "busy": p["status"] in BUSY,
                   "edits": postpro.edits_of(p) if p["file"] else None} for p in pages],
        "layout": book_settings.layout(book),
        "cover_design": book_settings.cover_design(book),
        "has_cover": bool(book["cover_file"]),
        "page_count": count,
        "min_pages": kdp.KDP_MIN_PAGES,
        "spine_in": round(kdp.spine_width_in(count), 3),
        "spine_text_allowed": count >= kdp.MIN_PAGES_FOR_SPINE_TEXT,
    }


# --- Ordine delle pagine ----------------------------------------------------------------------

class Order(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=500)


@router.post("/api/books/{book_id}/order")
def reorder(book_id: str, body: Order, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    current = {p["id"] for p in book_pages(book_id)}
    if set(body.ids) != current or len(body.ids) != len(current):
        return error("L'elenco delle pagine non corrisponde al libro: ricarica la pagina.")
    for i, pid in enumerate(body.ids, start=1):
        update_page(pid, position=i)
    return {"ok": True}


# --- Ritocchi delle immagini ------------------------------------------------------------------

class Edits(BaseModel):
    thickness: int = 0
    clean: int = 0
    scale: int = 100
    threshold: int = 165
    rotate: int = 0
    flip: bool = False


def _editable(page_id: str, user: dict) -> dict:
    page = page_or_404(page_id, user)
    if not page["file"]:
        raise _NoImage()
    if page["status"] in BUSY:
        raise _Busy()
    return page


class _NoImage(Exception):
    pass


class _Busy(Exception):
    pass


@router.post("/api/pages/{page_id}/preview")
def preview(page_id: str, body: Edits, user: dict = Depends(current_user)):
    try:
        page = _editable(page_id, user)
    except _NoImage:
        return error("Questa pagina non ha un'immagine.")
    except _Busy:
        return error("La pagina è in lavorazione.")
    return Response(postpro.preview_png(page, body.model_dump()), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/api/pages/{page_id}/edits")
def save_edits(page_id: str, body: Edits, user: dict = Depends(current_user)):
    try:
        page = _editable(page_id, user)
    except _NoImage:
        return error("Questa pagina non ha un'immagine.")
    except _Busy:
        return error("La pagina è in lavorazione.")
    name = postpro.apply_edits(page, body.model_dump())
    return {"file": name}


class BulkEdits(BaseModel):
    edits: Edits
    fields: list[Literal["thickness", "clean", "scale", "threshold"]] = Field(min_length=1)


@router.post("/api/books/{book_id}/edits")
def save_edits_all(book_id: str, body: BulkEdits, user: dict = Depends(current_user)):
    """Applica alcuni ritocchi a tutte le pagine nel libro (le altre impostazioni di ogni pagina restano)."""
    book_or_404(book_id, user)
    done = 0
    for p in book_pages(book_id):
        if not p["file"] or not p["in_book"] or p["status"] in BUSY:
            continue
        current = postpro.edits_of(p)
        new = body.edits.model_dump()
        postpro.apply_edits(p, {**current, **{f: new[f] for f in body.fields}})
        done += 1
    log(book_id, "claude", "system", f"Ritocchi applicati a {done} pagine nel libro.")
    return {"done": done}


# --- Formato, pagine extra, copertina ---------------------------------------------------------

class Layout(BaseModel):
    trim: str
    single_sided: bool
    title_page: bool
    copyright_page: bool
    belongs_page: bool
    color_test_page: bool
    page_numbers: bool
    end_page: bool
    end_text: str = Field("", max_length=600)


@router.post("/api/books/{book_id}/layout")
def save_layout(book_id: str, body: Layout, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    if body.trim not in book_settings.TRIMS:
        return error("Formato non valido.")
    book_settings.save(book_id, "layout", body.model_dump())
    return {"ok": True}


class CoverDesign(BaseModel):
    accent: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    title_color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    band: Literal["top", "bottom"]
    band_opacity: float = Field(ge=0, le=1)
    title_size: int = Field(ge=18, le=48)
    show_subtitle: bool
    show_author: bool
    back_bg: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    back_text: str = Field("", max_length=1500)
    spine_text: bool


@router.post("/api/books/{book_id}/cover-design")
def save_cover_design(book_id: str, body: CoverDesign, user: dict = Depends(current_user)):
    book_or_404(book_id, user)
    book_settings.save(book_id, "cover_design", body.model_dump())
    return {"ok": True}


# --- Controllo pre-stampa ---------------------------------------------------------------------

@router.get("/api/books/{book_id}/preflight")
def run_preflight(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    checks = preflight.run(book, book_pages(book_id))
    return {"checks": checks, "errors": sum(c["level"] == "error" for c in checks),
            "warnings": sum(c["level"] == "warn" for c in checks), "listing": bool(parse_json(book["listing"]))}


