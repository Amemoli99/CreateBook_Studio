"""Controllo pre-stampa: verifica il libro rispetto ai requisiti di KDP prima del caricamento."""
import re

from PIL import Image

from . import book_settings, kdp, pricing
from .config import IMAGES_DIR
from .db import in_print, parse_json

# Nomi e marchi che Amazon rimuove dai libri (elenco indicativo, non completo).
TRADEMARKS = ["disney", "pixar", "marvel", "pokemon", "pokémon", "paw patrol", "bluey", "peppa", "frozen", "barbie",
              "lego", "minecraft", "fortnite", "hello kitty", "sonic", "mario", "spiderman", "spider-man", "batman",
              "harry potter", "star wars", "cocomelon", "my little pony", "transformers", "pj masks", "sesame street"]


def _check(level: str, area: str, text: str, page: int | None = None) -> dict:
    return {"level": level, "area": area, "text": text, "page": page}


def analyze_image(name: str) -> dict:
    img = Image.open(IMAGES_DIR / name)
    w, h = img.size
    bw = img.convert("1")
    black = bw.histogram()[0]
    band = max(4, w // 100)
    edges = [bw.crop((0, 0, w, band)), bw.crop((0, h - band, w, h)), bw.crop((0, 0, band, h)), bw.crop((w - band, 0, w, h))]
    touching = sum(1 for e in edges if e.histogram()[0] > 0)
    gray = 0
    if img.mode not in ("1",):
        hist = img.convert("L").histogram()
        gray = sum(hist[20:236]) / (w * h)
    return {"w": w, "h": h, "coverage": black / (w * h), "touching": touching, "gray": gray}


def run(book: dict, pages: list[dict]) -> list[dict]:
    lay = book_settings.layout(book)
    design = book_settings.cover_design(book)
    pub = book_settings.publishing(book)
    listing = parse_json(book["listing"])
    checks: list[dict] = []

    # --- Interni
    drawings = [p for p in pages if in_print(p)]
    count = kdp.interior_page_count(book, pages)
    if not drawings:
        checks.append(_check("error", "Interni", "Nessun disegno è nel libro."))
    if count < kdp.KDP_MIN_PAGES:
        checks.append(_check("error", "Interni", f"Il libro ha {count} pagine: KDP ne chiede almeno {kdp.KDP_MIN_PAGES}."))
    elif count > 300:
        checks.append(_check("warn", "Interni", f"{count} pagine: sopra le 300 KDP chiede un margine interno di almeno 0,625\"."))
    else:
        checks.append(_check("ok", "Interni", f"{len(drawings)} disegni, {count} pagine in formato {lay['trim'].replace('x', ' × ')} pollici."))

    trim = book_settings.TRIMS[lay["trim"]]
    box_in = (trim["w"] - 2 * kdp.MARGIN / kdp.INCH, trim["h"] - 2 * kdp.MARGIN / kdp.INCH)
    for p in drawings:
        try:
            a = analyze_image(p["file"])
        except OSError:
            checks.append(_check("error", "Pagine", "File dell'immagine mancante o danneggiato.", p["position"]))
            continue
        dpi = max(a["w"] / box_in[0], a["h"] / box_in[1])  # l'immagine è adattata dentro l'area di stampa
        if dpi < 300:
            checks.append(_check("warn", "Pagine", f"Risoluzione circa {int(dpi)} DPI (KDP consiglia almeno 300).", p["position"]))
        if a["coverage"] > 0.35:
            checks.append(_check("warn", "Pagine", f"Molto nero ({a['coverage']:.0%} della pagina): poco spazio da colorare e rischio che l'inchiostro trapassi.", p["position"]))
        elif a["coverage"] < 0.015:
            checks.append(_check("warn", "Pagine", "Pagina quasi vuota: il disegno potrebbe essere troppo chiaro o sottile.", p["position"]))
        if a["touching"] >= 2:
            checks.append(_check("warn", "Pagine", "Il disegno tocca i bordi: potrebbe sembrare tagliato. Riducilo in «Dimensione».", p["position"]))
        if a["gray"] > 0.01:
            checks.append(_check("warn", "Pagine", "Ci sono toni di grigio: applica un ritocco per renderla in bianco e nero puro.", p["position"]))
    if drawings and not any(c["area"] == "Pagine" for c in checks):
        checks.append(_check("ok", "Pagine", "Tutti i disegni: risoluzione, bianco e nero e margini a posto."))

    # --- Copertina
    if not book["cover_file"]:
        checks.append(_check("error", "Copertina", "Manca l'illustrazione di copertina (scheda Produzione → Copertina)."))
    else:
        checks.append(_check("ok", "Copertina", f"Dorso di {kdp.spine_width_in(count):.3f} pollici per {count} pagine."))
        if design["spine_text"] and count < kdp.MIN_PAGES_FOR_SPINE_TEXT:
            checks.append(_check("info", "Copertina", f"Sotto le {kdp.MIN_PAGES_FOR_SPINE_TEXT} pagine KDP non consente testo sul dorso: verrà omesso."))
        checks.append(_check("info", "Copertina", "Il codice a barre lo aggiunge KDP nel riquadro in basso a destra del retro: lì non c'è testo."))

    # --- Scheda Amazon
    if not listing:
        checks.append(_check("error", "Scheda Amazon", "Manca la scheda prodotto (scheda Amazon → Genera con Claude)."))
    else:
        if len(book["title"]) + len(book["subtitle"]) > 200:
            checks.append(_check("error", "Scheda Amazon", "Titolo e sottotitolo insieme superano i 200 caratteri ammessi da KDP."))
        desc = listing.get("description", "")
        if len(desc) > 4000:
            checks.append(_check("error", "Scheda Amazon", f"Descrizione di {len(desc)} caratteri: KDP ne ammette al massimo 4000."))
        kws = [k for k in listing.get("keywords", []) if k.strip()]
        if len(kws) < 7:
            checks.append(_check("warn", "Scheda Amazon", f"Parole chiave: {len(kws)} su 7 caselle disponibili."))
        if any(len(k) > 50 for k in kws):
            checks.append(_check("error", "Scheda Amazon", "Una parola chiave supera i 50 caratteri."))
        text = " ".join([book["title"], book["subtitle"], desc, *kws]).lower()
        found = [t for t in TRADEMARKS if re.search(rf"\b{re.escape(t)}\b", text)]
        if found:
            checks.append(_check("error", "Scheda Amazon", f"Contiene marchi protetti ({', '.join(found)}): Amazon può rimuovere il libro."))
        if not any(c["area"] == "Scheda Amazon" and c["level"] in ("error", "warn") for c in checks):
            checks.append(_check("ok", "Scheda Amazon", "Titolo, descrizione e parole chiave nei limiti di KDP."))

    # --- Prezzo
    rows = pricing.table(pub, count)
    main = next(r for r in rows if r["marketplace"] == pub["marketplace"])
    if not main["price"]:
        checks.append(_check("warn", "Prezzo", f"Nessun prezzo impostato per {main['label']} (scheda Amazon)."))
    elif main["royalty"] is not None and main["royalty"] <= 0:
        checks.append(_check("error", "Prezzo", f"Con {main['symbol']}{main['price']:.2f} su {main['label']} il guadagno è nullo o negativo."))
    else:
        checks.append(_check("ok", "Prezzo", f"{main['label']}: {main['symbol']}{main['price']:.2f}, guadagno stimato {main['symbol']}{main['royalty']:.2f} a copia."))

    checks.append(_check("info", "KDP", "Alla domanda sui contenuti generati con l'AI rispondi «Sì» per le immagini."))
    order = {"error": 0, "warn": 1, "info": 2, "ok": 3}
    return sorted(checks, key=lambda c: (order[c["level"]], c["area"], c["page"] or 0))
