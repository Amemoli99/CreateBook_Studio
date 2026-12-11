"""
Scheda Amazon: scheda prodotto, prezzi e guadagno, checklist KDP, stato della pubblicazione.

KDP non offre un'API pubblica per caricare libri e non permette di compilare il sito in
automatico: questa scheda prepara tutto e ti guida passo per passo nel caricamento.
"""
import json
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .. import ai, book_settings, kdp, pricing, preflight
from ..db import book_pages, execute, in_print, log, parse_json
from ..web import book_or_404, book_tab, current_user, error

router = APIRouter()

KDP_BOOKSHELF = "https://kdp.amazon.com/bookshelf"


@router.get("/books/{book_id}/amazon", response_class=HTMLResponse)
def publishing_page(request: Request, book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    return book_tab(request, user, book, "publishing", "book/publishing.html",
                    statuses=book_settings.STATUSES, marketplaces=pricing.MARKETPLACES, kdp_url=KDP_BOOKSHELF)


def generate_listing(book_id: str, user: dict):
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
    log(book_id, "claude", "claude", "Scheda Amazon pronta: la trovi nella scheda «Amazon».")
    return result.model_dump()


@router.post("/api/books/{book_id}/listing")
def listing(book_id: str, user: dict = Depends(current_user)):
    return generate_listing(book_id, user)


class ListingEdit(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    subtitle: str = Field("", max_length=200)
    author: str = Field("", max_length=100)
    description: str = Field(max_length=6000)
    keywords: list[str] = Field(max_length=7)
    categories: list[str] = Field(max_length=3)
    reading_age: str = Field("", max_length=20)


@router.put("/api/books/{book_id}/listing")
def save_listing(book_id: str, body: ListingEdit, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    old = parse_json(book["listing"]) or {}
    data = {**old, **body.model_dump(),
            "keywords": [k.strip() for k in body.keywords], "categories": [c.strip() for c in body.categories]}
    execute("UPDATE books SET listing = ?, title = ?, subtitle = ?, author = ? WHERE id = ?",
            json.dumps(data), body.title.strip(), body.subtitle.strip(), body.author.strip(), book_id)
    return {"ok": True}


def _checklist(book: dict, listing: dict | None, pub: dict, page_count: int) -> list[dict]:
    """I tre passaggi di KDP per un libro cartaceo, con i valori da copiare."""
    lay = book_settings.layout(book)
    trim = book_settings.TRIMS[lay["trim"]]
    l = listing or {}
    return [
        {"step": "1. Dettagli del libro", "items": [
            {"id": "lang", "label": "Lingua", "value": book["language"]},
            {"id": "title", "label": "Titolo", "value": book["title"], "copy": True},
            {"id": "subtitle", "label": "Sottotitolo", "value": book["subtitle"], "copy": True},
            {"id": "author", "label": "Autore", "value": book["author"] or "— inseriscilo nella scheda prodotto —", "copy": bool(book["author"])},
            {"id": "description", "label": "Descrizione", "value": l.get("description", "— genera la scheda prodotto —"), "copy": bool(l), "html": True},
            {"id": "rights", "label": "Diritti di pubblicazione", "value": "«Possiedo il copyright e i diritti di pubblicazione necessari»"},
            {"id": "keywords", "label": "Parole chiave (7 caselle)", "list": l.get("keywords", [])},
            {"id": "categories", "label": "Categorie", "list": l.get("categories", [])},
            {"id": "age", "label": "Età di lettura", "value": l.get("reading_age", "")},
            {"id": "adult", "label": "Contenuti per adulti", "value": "No"},
        ]},
        {"step": "2. Contenuto del libro", "items": [
            {"id": "isbn", "label": "ISBN", "value": "Ottieni un ISBN gratuito di KDP (oppure usa il tuo)"},
            {"id": "print", "label": "Opzioni di stampa", "value": "Interni bianco e nero · carta bianca"},
            {"id": "trim", "label": "Formato (trim size)", "value": f"{trim['w']} × {trim['h']} in"},
            {"id": "bleed", "label": "Impostazioni abbondanza", "value": "Nessuna abbondanza (No bleed)"},
            {"id": "finish", "label": "Finitura copertina", "value": "Lucida (consigliata per i libri per bambini)"},
            {"id": "interior", "label": "Carica gli interni", "download": f"/books/{book['id']}/interior.pdf", "value": f"PDF, {page_count} pagine"},
            {"id": "cover", "label": "Carica la copertina", "download": f"/books/{book['id']}/cover.pdf", "value": "«Carica una copertina che hai già» → PDF"},
            {"id": "ai", "label": "Contenuti generati con l'AI", "value": "Sì · Immagini: generate con l'AI (strumento: OpenAI). Testo: solo frontespizio e scheda."},
            {"id": "previewer", "label": "Anteprima", "value": "Apri il «Previewer» di KDP e sfoglia tutte le pagine"},
        ]},
        {"step": "3. Diritti e prezzi", "items": [
            {"id": "territories", "label": "Territori", "value": "Tutti i territori (diritti mondiali)"},
            {"id": "market", "label": "Marketplace principale", "value": pricing.MARKETPLACES[pub["marketplace"]]["label"]},
            {"id": "prices", "label": "Prezzi di listino", "value": "Inserisci i prezzi della tabella qui sopra"},
            {"id": "proof", "label": "Copia di prova", "value": "Ordina una copia di prova prima di pubblicare"},
            {"id": "publish", "label": "Pubblica", "value": "Premi «Pubblica il tuo libro cartaceo»: la revisione richiede fino a 72 ore"},
        ]},
    ]


@router.get("/api/books/{book_id}/publishing")
def publishing_state(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    pub = book_settings.publishing(book)
    listing_data = parse_json(book["listing"])
    count = kdp.interior_page_count(book, pages)
    checks = preflight.run(book, pages)
    asin = pub["asin"].strip()
    return {
        "book": {k: book[k] for k in ("id", "title", "subtitle", "author", "language", "cover_file")},
        "listing": listing_data,
        "publishing": pub,
        "pricing": pricing.table(pub, count),
        "page_count": count,
        "checklist": _checklist(book, listing_data, pub, count),
        "preflight": {"errors": sum(c["level"] == "error" for c in checks), "warnings": sum(c["level"] == "warn" for c in checks)},
        "amazon_url": f"https://www.{pub['marketplace']}/dp/{asin}" if asin else "",
    }


class PriceRow(BaseModel):
    price: Optional[float] = Field(None, ge=0, le=1000)
    cost: Optional[float] = Field(None, ge=0, le=100)


class Publishing(BaseModel):
    status: str
    marketplace: str
    prices: dict[str, PriceRow] = {}
    royalty_rate: float = Field(60, ge=0, le=100)
    asin: str = Field("", max_length=20)
    isbn: str = Field("", max_length=20)
    published_on: str = Field("", max_length=20)
    notes: str = Field("", max_length=4000)
    checklist: dict[str, bool] = {}


@router.post("/api/books/{book_id}/publishing")
def save_publishing(book_id: str, body: Publishing, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    if body.status not in book_settings.STATUSES or body.marketplace not in pricing.MARKETPLACES:
        return error("Stato o marketplace non valido.")
    data = body.model_dump()
    data["prices"] = {k: v for k, v in data["prices"].items() if k in pricing.MARKETPLACES}
    old = book_settings.publishing(book)
    book_settings.save(book_id, "publishing", data)
    if old["status"] != body.status:
        log(book_id, "claude", "system", f"Stato della pubblicazione: {book_settings.STATUSES[body.status]}.")
    return {"ok": True}
