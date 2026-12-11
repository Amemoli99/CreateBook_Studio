"""
PDF pronti per Amazon KDP: interni (8,5 x 11 pollici, B/N, senza abbondanza) e copertina completa.
Prima di pubblicare, confronta le misure con il calcolatore copertine di KDP.
"""
import datetime
import io
import re

from reportlab.lib.colors import Color, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .config import IMAGES_DIR
from .db import in_print

INCH = 72
TRIM_W, TRIM_H = 8.5 * INCH, 11 * INCH
IMAGE_W, IMAGE_H = 7.5 * INCH, 10 * INCH
BLEED = 0.125 * INCH
SPINE_PER_PAGE_IN = 0.002252  # carta bianca, interni in bianco e nero
MIN_PAGES_FOR_SPINE_TEXT = 79
KDP_MIN_PAGES = 24

LABELS = {
    "Italiano": ("Tutti i diritti riservati. Nessuna parte di questo libro può essere riprodotta senza il permesso dell'autore, salvo per uso personale.",
                 "Questo libro appartiene a:", "Illustrazioni create con l'aiuto di strumenti di intelligenza artificiale."),
    "English": ("All rights reserved. No part of this book may be reproduced without the author's permission, except for personal use.",
                "This book belongs to:", "Illustrations created with the help of artificial intelligence tools."),
    "Español": ("Todos los derechos reservados. Ninguna parte de este libro puede reproducirse sin permiso del autor, salvo para uso personal.",
                "Este libro pertenece a:", "Ilustraciones creadas con ayuda de herramientas de inteligencia artificial."),
    "Français": ("Tous droits réservés. Aucune partie de ce livre ne peut être reproduite sans l'autorisation de l'auteur, sauf pour un usage personnel.",
                 "Ce livre appartient à :", "Illustrations créées avec l'aide d'outils d'intelligence artificielle."),
    "Deutsch": ("Alle Rechte vorbehalten. Kein Teil dieses Buches darf ohne Genehmigung des Autors vervielfältigt werden, außer für den persönlichen Gebrauch.",
                "Dieses Buch gehört:", "Illustrationen mit Hilfe von Werkzeugen der künstlichen Intelligenz erstellt."),
}


def interior_page_count(drawings: int) -> int:
    return 4 + drawings * 2


def _safe(text: str) -> str:
    """I font standard del PDF coprono solo l'alfabeto latino."""
    text = (text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
            .replace("–", "-").replace("—", "-").replace("…", "..."))
    return "".join(ch for ch in text if ch == "\n" or 0x20 <= ord(ch) <= 0xFF or ch == "€")


def _wrap(c: canvas.Canvas, text: str, font: str, size: float, max_w: float) -> list[str]:
    lines = []
    for para in _safe(text).split("\n"):
        line = ""
        for word in para.split():
            cand = f"{line} {word}".strip()
            if c.stringWidth(cand, font, size) > max_w and line:
                lines.append(line)
                line = word
            else:
                line = cand
        lines.append(line)
    return lines


def _centered(c, text, font, size, y, max_w, cx, color=None) -> float:
    c.setFont(font, size)
    if color is not None:
        c.setFillColor(color)
    for line in _wrap(c, text, font, size, max_w):
        c.drawCentredString(cx, y, line)
        y -= size * 1.25
    return y


def build_interior(book: dict, pages: list[dict]) -> bytes:
    ready = [p for p in pages if in_print(p)]
    rights, belongs, ai_note = LABELS.get(book["language"], LABELS["English"])
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(TRIM_W, TRIM_H))
    c.setTitle(_safe(book["title"]))
    c.setAuthor(_safe(book["author"]))
    text_w = TRIM_W - 2 * INCH

    # 1. Frontespizio (destra)
    y = _centered(c, book["title"], "Helvetica-Bold", 34, TRIM_H * 0.62, text_w, TRIM_W / 2)
    y = _centered(c, book["subtitle"], "Helvetica", 16, y - 18, text_w, TRIM_W / 2)
    if book["author"]:
        _centered(c, book["author"], "Helvetica", 14, y - 40, text_w, TRIM_W / 2)
    c.showPage()

    # 2. Copyright (sinistra)
    year = datetime.date.today().year
    y = 2.6 * INCH
    c.setFont("Helvetica", 9)
    for block in (f"Copyright © {year} {book['author']}".strip(), rights, ai_note):
        for line in _wrap(c, block, "Helvetica", 9, text_w):
            c.drawString(INCH, y, line)
            y -= 12
        y -= 8
    c.showPage()

    # 3. "Questo libro appartiene a" (destra) + 4. retro bianco
    _centered(c, belongs, "Helvetica-Bold", 26, TRIM_H * 0.6, text_w, TRIM_W / 2)
    c.setLineWidth(1.5)
    c.line(1.75 * INCH, TRIM_H * 0.6 - 1.2 * INCH, TRIM_W - 1.75 * INCH, TRIM_H * 0.6 - 1.2 * INCH)
    c.showPage()
    c.showPage()

    # 5. Ogni disegno su una pagina di destra, retro bianco (i pennarelli non rovinano il disegno dopo)
    for p in ready:
        img = ImageReader(str(IMAGES_DIR / p["file"]))
        iw, ih = img.getSize()
        scale = min(IMAGE_W / iw, IMAGE_H / ih)
        w, h = iw * scale, ih * scale
        c.drawImage(img, (TRIM_W - w) / 2, (TRIM_H - h) / 2, w, h)
        c.showPage()
        c.showPage()

    c.save()
    return buf.getvalue()


def strip_html(html: str) -> str:
    text = re.sub(r"<\s*(br|/p|/li)\s*/?>", "\n", html, flags=re.I)
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build_cover(book: dict, page_count: int, back_text: str) -> bytes:
    if not book["cover_file"]:
        raise ValueError("Genera prima l'illustrazione di copertina.")
    spine = page_count * SPINE_PER_PAGE_IN * INCH
    width = BLEED + TRIM_W + spine + TRIM_W + BLEED
    height = BLEED + TRIM_H + BLEED
    front_x = BLEED + TRIM_W + spine
    accent = Color(0.98, 0.55, 0.15)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setTitle(_safe(book["title"]) + " - cover")

    # Retro: sfondo chiaro, descrizione, spazio libero in basso a destra per il codice a barre KDP.
    c.setFillColor(Color(1, 0.97, 0.9))
    c.rect(0, 0, BLEED + TRIM_W, height, stroke=0, fill=1)
    c.setFillColor(accent)
    c.rect(0, height - BLEED - 0.9 * INCH, BLEED + TRIM_W, 0.9 * INCH + BLEED, stroke=0, fill=1)
    c.setFillColor(Color(0.15, 0.15, 0.2))
    c.setFont("Helvetica", 14)
    y = height - BLEED - 2 * INCH
    for line in _wrap(c, back_text, "Helvetica", 14, TRIM_W - 1.5 * INCH):
        if y < 3 * INCH:
            break
        c.drawString(BLEED + 0.75 * INCH, y, line)
        y -= 20

    # Dorso (testo solo se KDP lo consente)
    c.setFillColor(accent)
    c.rect(BLEED + TRIM_W, 0, spine, height, stroke=0, fill=1)
    if page_count >= MIN_PAGES_FOR_SPINE_TEXT:
        size = min(spine * 0.5, 16)
        c.saveState()
        c.translate(BLEED + TRIM_W + spine / 2, height / 2)
        c.rotate(-90)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", size)
        c.drawCentredString(0, -size * 0.35, _safe(book["title"])[:60])
        c.restoreState()

    # Fronte: illustrazione a piena pagina e titolo in una fascia in alto
    c.drawImage(ImageReader(str(IMAGES_DIR / book["cover_file"])), front_x, 0, TRIM_W + BLEED, height)
    band_h = 2.6 * INCH
    c.setFillColor(Color(1, 1, 1, alpha=0.88))
    c.setStrokeColor(accent)
    c.setLineWidth(3)
    c.roundRect(front_x + 0.4 * INCH, height - BLEED - 0.4 * INCH - band_h, TRIM_W - 0.8 * INCH, band_h, 12, stroke=1, fill=1)
    cx = front_x + TRIM_W / 2
    ty = height - BLEED - 0.4 * INCH - 0.75 * INCH
    ty = _centered(c, book["title"], "Helvetica-Bold", 32, ty, TRIM_W - 1.4 * INCH, cx, Color(0.12, 0.12, 0.2))
    _centered(c, book["subtitle"], "Helvetica", 14, ty - 4, TRIM_W - 1.6 * INCH, cx, Color(0.25, 0.25, 0.3))

    c.save()
    return buf.getvalue()
