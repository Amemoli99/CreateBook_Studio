"""File: immagini e PDF per KDP."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..web import book_or_404, current_user, pdf_response

from .. import kdp
from ..config import IMAGES_DIR
from ..db import book_pages, one, parse_json

router = APIRouter()


@router.get("/images/{name}")
def image(name: str, user: dict = Depends(current_user)):
    name = Path(name).name
    owner = one(
        """SELECT b.user_id FROM pages p JOIN books b ON b.id = p.book_id WHERE p.file = ? OR p.original_file = ?
           UNION SELECT user_id FROM books WHERE cover_file = ?
           UNION SELECT b.user_id FROM events e JOIN books b ON b.id = e.book_id WHERE e.image = ?""",
        name, name, name, name,
    )
    path = IMAGES_DIR / name
    if not owner or owner["user_id"] != user["id"] or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/books/{book_id}/interior.pdf")
def interior_pdf(book_id: str, inline: bool = False, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    count = kdp.interior_page_count(book, pages)
    if count < kdp.KDP_MIN_PAGES:
        raise HTTPException(400, f"Il libro ha {count} pagine: KDP ne chiede almeno {kdp.KDP_MIN_PAGES}. "
                                 "Metti più disegni nel libro o attiva altre pagine extra.")
    return pdf_response(kdp.build_interior(book, pages), f"interni-{book_id[:8]}.pdf", inline)


@router.get("/books/{book_id}/cover.pdf")
def cover_pdf(book_id: str, inline: bool = False, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    if not book["cover_file"]:
        raise HTTPException(400, "Genera prima l'illustrazione di copertina.")
    listing_data = parse_json(book["listing"])
    back = kdp.strip_html(listing_data["description"]) if listing_data else book["subtitle"]
    count = kdp.interior_page_count(book, book_pages(book_id))
    return pdf_response(kdp.build_cover(book, count, back), f"copertina-{book_id[:8]}.pdf", inline)
