"""Impostazioni di ogni libro, con i valori predefiniti: formato e pagine, copertina, pubblicazione."""
import json

from .db import execute

# Formati KDP adatti ai libri da colorare (larghezza x altezza in pollici).
TRIMS = {
    "8.5x11": {"label": "8,5 × 11 in (21,6 × 27,9 cm) — il più usato", "w": 8.5, "h": 11.0},
    "8.27x11.69": {"label": "A4 (21 × 29,7 cm)", "w": 8.27, "h": 11.69},
    "8x10": {"label": "8 × 10 in (20,3 × 25,4 cm)", "w": 8.0, "h": 10.0},
    "8.5x8.5": {"label": "8,5 × 8,5 in quadrato (21,6 × 21,6 cm)", "w": 8.5, "h": 8.5},
}

END_TEXT = {
    "Italiano": "Grazie per aver colorato con noi! Se il libro ti è piaciuto, una recensione su Amazon ci aiuta moltissimo.",
    "English": "Thank you for coloring with us! If you enjoyed this book, a review on Amazon helps us a lot.",
    "Español": "¡Gracias por colorear con nosotros! Si te ha gustado este libro, una reseña en Amazon nos ayuda mucho.",
    "Français": "Merci d'avoir colorié avec nous ! Si ce livre vous a plu, un avis sur Amazon nous aide beaucoup.",
    "Deutsch": "Danke fürs Ausmalen! Wenn dir das Buch gefallen hat, hilft uns eine Rezension auf Amazon sehr.",
}

LAYOUT_DEFAULT = {
    "trim": "8.5x11",
    "single_sided": True,      # disegni solo sulle pagine di destra, retro bianco
    "title_page": True,
    "copyright_page": True,
    "belongs_page": True,
    "color_test_page": False,  # pagina con quadratini per provare i colori
    "page_numbers": False,
    "end_page": True,
    "end_text": "",            # vuoto = testo predefinito nella lingua del libro
}

COVER_DEFAULT = {
    "accent": "#f98c26",
    "title_color": "#1f1f33",
    "band": "top",             # top | bottom: posizione della fascia del titolo
    "band_opacity": 0.88,
    "title_size": 32,
    "show_subtitle": True,
    "show_author": True,
    "back_bg": "#fff8e6",
    "back_text": "",           # vuoto = descrizione della scheda Amazon
    "spine_text": True,        # KDP lo consente solo da 79 pagine in su
}

PUBLISHING_DEFAULT = {
    "status": "draft",
    "marketplace": "amazon.it",
    "prices": {},              # marketplace -> {"price": float, "cost": float}
    "royalty_rate": 60,
    "asin": "",
    "isbn": "",
    "published_on": "",
    "notes": "",
    "checklist": {},           # id voce -> true
}

STATUSES = {
    "draft": "Bozza",
    "ready": "Pronto da caricare",
    "uploaded": "Caricato su KDP",
    "review": "In revisione Amazon",
    "live": "Pubblicato",
    "paused": "Sospeso",
}


def _load(value: str | None, default: dict) -> dict:
    data = json.loads(value) if value else {}
    return {**default, **{k: v for k, v in data.items() if k in default}}


def layout(book: dict) -> dict:
    data = _load(book.get("layout"), LAYOUT_DEFAULT)
    if data["trim"] not in TRIMS:
        data["trim"] = LAYOUT_DEFAULT["trim"]
    if not data["end_text"]:
        data["end_text"] = END_TEXT.get(book["language"], END_TEXT["English"])
    return data


def cover_design(book: dict) -> dict:
    return _load(book.get("cover_design"), COVER_DEFAULT)


def publishing(book: dict) -> dict:
    return _load(book.get("publishing"), PUBLISHING_DEFAULT)


def save(book_id: str, column: str, data: dict) -> None:
    assert column in ("layout", "cover_design", "publishing")
    execute(f"UPDATE books SET {column} = ? WHERE id = ?", json.dumps(data), book_id)
