"""Menu laterale del libro: le tre fasi, le loro sezioni e a che punto è ciascuna."""
from . import book_settings, kdp
from .db import book_pages, in_print

PHASES = [
    {"key": "production", "label": "Produzione", "suffix": "", "sections": [
        ("work", "Pannelli e pagine"),
        ("cover-art", "Illustrazione copertina"),
    ]},
    {"key": "postproduction", "label": "Post-produzione", "suffix": "/post-produzione", "sections": [
        ("pages", "Pagine e ritocco"),
        ("layout", "Formato e pagine extra"),
        ("cover", "Copertina"),
        ("check", "Anteprima e controllo"),
    ]},
    {"key": "publishing", "label": "Amazon", "suffix": "/amazon", "sections": [
        ("listing", "Scheda prodotto"),
        ("prices", "Prezzi e guadagno"),
        ("upload", "Caricamento su KDP"),
        ("status", "Stato della pubblicazione"),
    ]},
]


def sidebar(book: dict, active: str) -> list[dict]:
    pages = book_pages(book["id"])
    in_book = sum(1 for p in pages if in_print(p))
    count = kdp.interior_page_count(book, pages)
    enough = count >= kdp.KDP_MIN_PAGES and in_book > 0
    lay = book_settings.layout(book)
    pub = book_settings.publishing(book)
    ticked = sum(1 for v in pub["checklist"].values() if v)

    production_done = enough and bool(book["cover_file"])
    summaries = {
        "production": (f"{in_book}/{len(pages)} pagine nel libro · copertina {'✓' if book['cover_file'] else '—'}",
                       production_done),
        "postproduction": (f"{count} pagine · {lay['trim'].replace('x', ' × ')} in",
                           production_done and bool(book.get("layout")) and bool(book.get("cover_design"))),
        "publishing": (f"{book_settings.STATUSES[pub['status']]} · passi KDP spuntati: {ticked}",
                       pub["status"] == "live"),
    }
    out = []
    for i, ph in enumerate(PHASES, start=1):
        summary, done = summaries[ph["key"]]
        out.append({**ph, "n": i, "url": f"/books/{book['id']}{ph['suffix']}", "summary": summary,
                    "done": done, "active": ph["key"] == active})
    return out
