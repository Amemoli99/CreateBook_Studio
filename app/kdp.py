"""
PDF pronti per Amazon KDP: interni (bianco e nero, senza abbondanza) e copertina completa.
Le scelte vengono dalla scheda Post-produzione (formato, pagine extra, grafica copertina).
Prima di pubblicare, confronta le misure con il calcolatore copertine di KDP.
"""
import datetime
import io
import re

from reportlab.lib.colors import Color, HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from . import book_settings
from .config import IMAGES_DIR
from .db import in_print

INCH = 72
MARGIN = 0.5 * INCH          # margine attorno ai disegni (KDP chiede almeno 0,375" interno fino a 150 pagine)
BLEED = 0.125 * INCH
SPINE_PER_PAGE_IN = 0.002252  # carta bianca, interni in bianco e nero
MIN_PAGES_FOR_SPINE_TEXT = 79
KDP_MIN_PAGES = 24
KDP_MAX_PAGES = 828

LABELS = {
    "Italiano": ("Tutti i diritti riservati. Nessuna parte di questo libro può essere riprodotta senza il permesso dell'autore, salvo per uso personale.",
                 "Questo libro appartiene a:", "Illustrazioni create con l'aiuto di strumenti di intelligenza artificiale.",
                 "Prova qui i tuoi colori", "Grazie!"),
    "English": ("All rights reserved. No part of this book may be reproduced without the author's permission, except for personal use.",
                "This book belongs to:", "Illustrations created with the help of artificial intelligence tools.",
                "Test your colors here", "Thank you!"),
    "Español": ("Todos los derechos reservados. Ninguna parte de este libro puede reproducirse sin permiso del autor, salvo para uso personal.",
                "Este libro pertenece a:", "Ilustraciones creadas con ayuda de herramientas de inteligencia artificial.",
                "Prueba aquí tus colores", "¡Gracias!"),
    "Français": ("Tous droits réservés. Aucune partie de ce livre ne peut être reproduite sans l'autorisation de l'auteur, sauf pour un usage personnel.",
                 "Ce livre appartient à :", "Illustrations créées avec l'aide d'outils d'intelligence artificielle.",
                 "Teste tes couleurs ici", "Merci !"),
    "Deutsch": ("Alle Rechte vorbehalten. Kein Teil dieses Buches darf ohne Genehmigung des Autors vervielfältigt werden, außer für den persönlichen Gebrauch.",
                "Dieses Buch gehört:", "Illustrationen mit Hilfe von Werkzeugen der künstlichen Intelligenz erstellt.",
                "Teste hier deine Farben", "Danke!"),
}


def trim_pt(layout: dict) -> tuple[float, float]:
    t = book_settings.TRIMS[layout["trim"]]
    return t["w"] * INCH, t["h"] * INCH


# --- Piano delle pagine (serve anche per contare le pagine senza creare il PDF) -------------

def plan_interior(book: dict, pages: list[dict]) -> list[tuple]:
    """Elenco ordinato delle pagine fisiche: ("title",), ("drawing", page), ("blank",) …"""
    lay = book_settings.layout(book)
    plan: list[tuple] = []
    if lay["title_page"]:
        plan.append(("title",))
    if lay["copyright_page"]:
        plan.append(("copyright",))
    if lay["belongs_page"]:
        if len(plan) % 2 == 1:
            plan.append(("blank",))  # resta su una pagina di destra
        plan.append(("belongs",))
    if lay["color_test_page"]:
        if len(plan) % 2 == 1:
            plan.append(("blank",))
        plan.append(("color_test",))
    drawings = [p for p in pages if in_print(p)]
    if lay["single_sided"] and len(plan) % 2 == 1:
        plan.append(("blank",))  # il primo disegno inizia a destra
    for p in drawings:
        plan.append(("drawing", p))
        if lay["single_sided"]:
            plan.append(("blank",))
    if lay["end_page"]:
        if len(plan) % 2 == 1:
            plan.append(("blank",))
        plan.append(("end",))
    if len(plan) % 2 == 1:
        plan.append(("blank",))  # numero pari di pagine
    return plan


def interior_page_count(book: dict, pages: list[dict]) -> int:
    return len(plan_interior(book, pages))


def spine_width_in(page_count: int) -> float:
    return page_count * SPINE_PER_PAGE_IN


# --- Testo --------------------------------------------------------------------------------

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


# --- Interni ------------------------------------------------------------------------------

def build_interior(book: dict, pages: list[dict]) -> bytes:
    lay = book_settings.layout(book)
    W, H = trim_pt(lay)
    rights, belongs, ai_note, color_test, thanks = LABELS.get(book["language"], LABELS["English"])
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(_safe(book["title"]))
    c.setAuthor(_safe(book["author"]))
    text_w = W - 2 * INCH
    box_w, box_h = W - 2 * MARGIN, H - 2 * MARGIN

    for number, item in enumerate(plan_interior(book, pages), start=1):
        kind = item[0]
        if kind == "title":
            y = _centered(c, book["title"], "Helvetica-Bold", 34, H * 0.62, text_w, W / 2)
            y = _centered(c, book["subtitle"], "Helvetica", 16, y - 18, text_w, W / 2)
            if book["author"]:
                _centered(c, book["author"], "Helvetica", 14, y - 40, text_w, W / 2)
        elif kind == "copyright":
            year = datetime.date.today().year
            y = 2.6 * INCH
            c.setFont("Helvetica", 9)
            for block in (f"Copyright © {year} {book['author']}".strip(), rights, ai_note):
                for line in _wrap(c, block, "Helvetica", 9, text_w):
                    c.drawString(INCH, y, line)
                    y -= 12
                y -= 8
        elif kind == "belongs":
            _centered(c, belongs, "Helvetica-Bold", 26, H * 0.6, text_w, W / 2)
            c.setLineWidth(1.5)
            c.line(1.75 * INCH, H * 0.6 - 1.2 * INCH, W - 1.75 * INCH, H * 0.6 - 1.2 * INCH)
        elif kind == "color_test":
            _centered(c, color_test, "Helvetica-Bold", 24, H - 1.4 * INCH, text_w, W / 2)
            cols, rows, gap = 4, 6, 0.25 * INCH
            cell = min((W - 2 * INCH - (cols - 1) * gap) / cols, (H - 3 * INCH - (rows - 1) * gap) / rows)
            x0 = (W - (cols * cell + (cols - 1) * gap)) / 2
            y0 = H - 2 * INCH - cell
            c.setLineWidth(2)
            for r in range(rows):
                for col in range(cols):
                    c.roundRect(x0 + col * (cell + gap), y0 - r * (cell + gap), cell, cell, 10, stroke=1, fill=0)
        elif kind == "drawing":
            p = item[1]
            img = ImageReader(str(IMAGES_DIR / p["file"]))
            iw, ih = img.getSize()
            scale = min(box_w / iw, box_h / ih)
            w, h = iw * scale, ih * scale
            c.drawImage(img, (W - w) / 2, (H - h) / 2, w, h)
            if lay["page_numbers"]:
                c.setFont("Helvetica", 9)
                c.drawCentredString(W / 2, 0.3 * INCH, str(number))
        elif kind == "end":
            y = _centered(c, thanks, "Helvetica-Bold", 30, H * 0.6, text_w, W / 2)
            _centered(c, lay["end_text"], "Helvetica", 15, y - 20, text_w - INCH, W / 2)
        c.showPage()

    c.save()
    return buf.getvalue()


# --- Copertina ----------------------------------------------------------------------------

def strip_html(html: str) -> str:
    text = re.sub(r"<\s*(br|/p|/li)\s*/?>", "\n", html, flags=re.I)
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _color(value: str, fallback: str) -> Color:
    try:
        return HexColor(value)
    except (ValueError, TypeError):
        return HexColor(fallback)


def cover_geometry(book: dict, page_count: int) -> dict:
    W, H = trim_pt(book_settings.layout(book))
    spine = spine_width_in(page_count) * INCH
    return {"trim_w": W, "trim_h": H, "spine": spine,
            "width": BLEED + W + spine + W + BLEED, "height": BLEED + H + BLEED}


def build_cover(book: dict, page_count: int, back_text: str) -> bytes:
    if not book["cover_file"]:
        raise ValueError("Genera prima l'illustrazione di copertina.")
    d = book_settings.cover_design(book)
    g = cover_geometry(book, page_count)
    W, spine, width, height = g["trim_w"], g["spine"], g["width"], g["height"]
    front_x = BLEED + W + spine
    accent = _color(d["accent"], "#f98c26")
    title_color = _color(d["title_color"], "#1f1f33")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setTitle(_safe(book["title"]) + " - cover")

    # Retro: sfondo, descrizione, spazio libero in basso a destra per il codice a barre KDP.
    c.setFillColor(_color(d["back_bg"], "#fff8e6"))
    c.rect(0, 0, BLEED + W, height, stroke=0, fill=1)
    c.setFillColor(accent)
    c.rect(0, height - BLEED - 0.9 * INCH, BLEED + W, 0.9 * INCH + BLEED, stroke=0, fill=1)
    c.setFillColor(Color(0.15, 0.15, 0.2))
    c.setFont("Helvetica", 14)
    y = height - BLEED - 2 * INCH
    for line in _wrap(c, d["back_text"] or back_text, "Helvetica", 14, W - 1.5 * INCH):
        if y < 3 * INCH:
            break
        c.drawString(BLEED + 0.75 * INCH, y, line)
        y -= 20

    # Dorso (testo solo se KDP lo consente)
    c.setFillColor(accent)
    c.rect(BLEED + W, 0, spine, height, stroke=0, fill=1)
    if d["spine_text"] and page_count >= MIN_PAGES_FOR_SPINE_TEXT:
        size = min(spine * 0.5, 16)
        c.saveState()
        c.translate(BLEED + W + spine / 2, height / 2)
        c.rotate(-90)
        c.setFillColor(Color(1, 1, 1))
        c.setFont("Helvetica-Bold", size)
        c.drawCentredString(0, -size * 0.35, _safe(book["title"])[:60])
        c.restoreState()

    # Fronte: illustrazione che riempie il pannello (ritagliata se le proporzioni non coincidono)
    art = ImageReader(str(IMAGES_DIR / book["cover_file"]))
    aw, ah = art.getSize()
    panel_w, panel_h = W + BLEED, height
    s = max(panel_w / aw, panel_h / ah)
    dw, dh = aw * s, ah * s
    c.saveState()
    clip = c.beginPath()
    clip.rect(front_x, 0, panel_w, panel_h)
    c.clipPath(clip, stroke=0, fill=0)
    c.drawImage(art, front_x + (panel_w - dw) / 2, (panel_h - dh) / 2, dw, dh)
    c.restoreState()

    # Fascia del titolo
    size = max(18, min(48, int(d["title_size"])))
    lines = len(_wrap(c, book["title"], "Helvetica-Bold", size, W - 1.4 * INCH))
    band_h = 0.9 * INCH + lines * size * 1.25 + (0.5 * INCH if d["show_subtitle"] else 0) + (0.35 * INCH if d["show_author"] and book["author"] else 0)
    band_y = height - BLEED - 0.4 * INCH - band_h if d["band"] == "top" else BLEED + 0.4 * INCH
    white = Color(1, 1, 1, alpha=max(0.0, min(1.0, float(d["band_opacity"]))))
    c.setFillColor(white)
    c.setStrokeColor(accent)
    c.setLineWidth(3)
    c.roundRect(front_x + 0.4 * INCH, band_y, W - 0.8 * INCH, band_h, 12, stroke=1, fill=1)
    cx = front_x + W / 2
    ty = band_y + band_h - 0.45 * INCH - size * 0.8
    ty = _centered(c, book["title"], "Helvetica-Bold", size, ty, W - 1.4 * INCH, cx, title_color)
    if d["show_subtitle"]:
        ty = _centered(c, book["subtitle"], "Helvetica", 14, ty - 4, W - 1.6 * INCH, cx, Color(0.25, 0.25, 0.3))
    if d["show_author"] and book["author"]:
        _centered(c, book["author"], "Helvetica-Oblique", 13, ty - 6, W - 1.6 * INCH, cx, Color(0.3, 0.3, 0.35))

    c.save()
    return buf.getvalue()
