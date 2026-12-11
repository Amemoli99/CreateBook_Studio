"""File: immagini e PDF per KDP."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..web import book_or_404, current_user, pdf_response

from .. import kdp
from ..config import IMAGES_DIR
from ..db import book_pages, in_print, one, parse_json

router = APIRouter()


@router.get("/images/{name}")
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


@router.get("/books/{book_id}/interior.pdf")
def interiorpdf_response(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    pages = book_pages(book_id)
    drawings = sum(1 for p in pages if in_print(p))
    if kdp.interior_page_count(drawings) < kdp.KDP_MIN_PAGES:
        raise HTTPException(400, f"Servono almeno {(kdp.KDP_MIN_PAGES - 4) // 2} disegni nel libro per KDP.")
    return pdf_response(kdp.build_interior(book, pages), f"interni-{book_id[:8]}.pdf")


@router.get("/books/{book_id}/cover.pdf")
def coverpdf_response(book_id: str, user: dict = Depends(current_user)):
    book = book_or_404(book_id, user)
    if not book["cover_file"]:
        raise HTTPException(400, "Genera prima la copertina.")
    drawings = sum(1 for p in book_pages(book_id) if in_print(p))
    listing_data = parse_json(book["listing"])
    back = kdp.strip_html(listing_data["description"]) if listing_data else book["subtitle"]
    return pdf_response(kdp.build_cover(book, kdp.interior_page_count(drawings), back), f"copertina-{book_id[:8]}.pdf")

