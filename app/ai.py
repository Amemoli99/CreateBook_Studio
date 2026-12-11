"""Tutto quello che fa Claude: piano del libro, controllo pagine, scheda Amazon, chat."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .claude_cli import ask
from .config import IMAGES_DIR

LANGUAGES = ["Italiano", "English", "Español", "Français", "Deutsch"]
AGES = ["2-4 anni", "4-8 anni", "6-10 anni", "8-12 anni"]


# --- Piano del libro ------------------------------------------------------------------------

class PlannedPage(BaseModel):
    title: str = Field(description="Nome breve della pagina, nella lingua del libro")
    scene: str = Field(description="Scena da disegnare, in inglese, 1-3 frasi")


class BookPlan(BaseModel):
    title: str = Field(description="Titolo commerciale nella lingua del libro, max 60 caratteri")
    subtitle: str = Field(description="Sottotitolo nella lingua del libro, max 120 caratteri")
    style_rules: str = Field(description="Regole visive comuni a tutte le pagine, in inglese")
    cover_scene: str = Field(description="Scena della copertina, in inglese, colorata, senza testo")
    pages: list[PlannedPage]


PLAN_SYSTEM = """You are an expert children's coloring book designer who publishes successful books on Amazon KDP.
Plan a coloring book from the user's brief.

Rules:
- Exactly the requested number of pages. Every scene must be clearly different (subject, action or setting), no near-duplicates.
- Scenes must suit the age range: for toddlers one big subject with very few large shapes; for older kids richer backgrounds but still colorable areas.
- Each scene describes one clear focal subject, what it is doing, and a simple setting. Friendly, cheerful, safe for children: nothing scary, violent or sad.
- Never use characters, brands, logos or names protected by copyright or trademark (Disney, Pixar, Pokémon, Paw Patrol, Bluey, Marvel, LEGO, Barbie, etc.). Invent original characters.
- No text, letters or numbers inside the drawings.
- style_rules keep every page visually consistent (same line weight, same character design, same level of detail).
- Title and subtitle are commercial, clear about theme and age, no keyword stuffing, no trademarked words."""


def plan_book(theme: str, age: str, language: str, pages: int, notes: str) -> BookPlan:
    prompt = (
        f"<theme>{theme}</theme>\n<age_range>{age}</age_range>\n"
        f"<book_language>{language}</book_language>\n<page_count>{pages}</page_count>\n"
        + (f"<extra_notes>{notes}</extra_notes>" if notes else "")
    )
    plan = ask(PLAN_SYSTEM, prompt, BookPlan, timeout=600)
    if len(plan.pages) < pages:
        raise ValueError(f"Claude ha pianificato {len(plan.pages)} pagine invece di {pages}. Riprova.")
    plan.pages = plan.pages[:pages]
    return plan


# --- Controllo qualità di una pagina ---------------------------------------------------------

class PageReview(BaseModel):
    ok: bool = Field(description="true se la pagina è pronta per la stampa")
    problems: list[str] = Field(description="Problemi trovati, in italiano, frasi brevi. Vuoto se ok")
    fixed_scene: str = Field(description="Se non ok: scena riscritta in inglese per evitare i problemi. Se ok: la scena originale")


REVIEW_SYSTEM = """You are the quality checker of a children's coloring book that will be printed by Amazon KDP.
Open the image file with the Read tool and inspect it carefully. Reject the page (ok=false) if ANY of these is true:
- gray shading, hatching, gradients, or large solid black filled areas (small details like pupils are fine)
- broken, sketchy or very thin lines; open shapes that make coloring hard
- any text, letters, numbers, signature or watermark
- anatomy errors (extra/missing fingers, legs, eyes, merged bodies), distorted faces
- detail too dense or areas too small for the stated age range
- subject not matching the scene, or important elements missing
- content not suitable for children, or anything resembling a copyrighted/trademarked character or logo
- the drawing touches or is cut by the image edges
Be strict but fair: approve clean, charming pages. Write problems in Italian."""


def review_page(file: str, scene: str, age: str, style_rules: str) -> PageReview:
    prompt = (
        f"Image to review: {IMAGES_DIR / file}\n<age_range>{age}</age_range>\n"
        f"<scene>{scene}</scene>\n<style_rules>{style_rules}</style_rules>"
    )
    return ask(REVIEW_SYSTEM, prompt, PageReview, read_dir=IMAGES_DIR)


# --- Scheda Amazon ---------------------------------------------------------------------------

class Listing(BaseModel):
    title: str
    subtitle: str
    description: str = Field(description="Descrizione Amazon; solo tag <b>, <i>, <br>, <ul>, <li>, <p>. 150-300 parole")
    keywords: list[str] = Field(description="Esattamente 7 frasi chiave KDP, max 50 caratteri ciascuna, senza marchi")
    categories: list[str] = Field(description="3 categorie Amazon consigliate, percorso completo")
    reading_age: str = Field(description="Fascia d'età per KDP, es. 4-8")
    tips: list[str] = Field(description="2-4 consigli pratici in italiano per pubblicare questo libro")


LISTING_SYSTEM = """You write Amazon KDP listings for children's coloring books that rank well and convert.
Write the listing in the book's language. Be accurate: describe only what the book actually contains
(number of illustrations, single-sided pages, 8.5x11 inch format, age range). Never use trademarked names,
competitor names, claims like "bestseller" or "#1", prices, or promises you cannot verify.
Keywords should be what parents and grandparents actually type (gift occasions, age, theme), not words already in the title.
Write tips in Italian."""


def write_listing(book: dict, page_titles: list[str]) -> Listing:
    prompt = (
        f"<book_language>{book['language']}</book_language>\n<current_title>{book['title']}</current_title>\n"
        f"<current_subtitle>{book['subtitle']}</current_subtitle>\n<theme>{book['theme']}</theme>\n"
        f"<age_range>{book['age']}</age_range>\n"
        f"<illustrations count=\"{len(page_titles)}\">{'; '.join(page_titles)}</illustrations>\n"
        "<format>Paperback 8.5x11 in, printed by Amazon KDP, black and white interior, "
        "each illustration on its own page with a blank back</format>"
    )
    return ask(LISTING_SYSTEM, prompt, Listing)


# --- Chat: le richieste che scrivi nel pannello Claude ---------------------------------------

class Action(BaseModel):
    type: Literal[
        "edit_page", "regenerate_page", "add_page", "delete_page",
        "update_book", "generate_all", "make_cover", "write_listing",
        "include_page", "exclude_page", "discard_image",
    ]
    page: Optional[int] = Field(None, description="Numero della pagina (posizione), dove serve")
    title: Optional[str] = Field(None, description="Nuovo nome della pagina, per edit_page/add_page")
    scene: Optional[str] = Field(None, description="Nuova scena in inglese, per edit_page/add_page")
    field: Optional[Literal["title", "subtitle", "author", "style_rules", "cover_scene"]] = None
    value: Optional[str] = Field(None, description="Nuovo valore per update_book")


class ChatReply(BaseModel):
    reply: str = Field(description="Risposta all'utente, in italiano, breve e concreta")
    actions: list[Action] = Field(description="Azioni da eseguire sul libro; vuoto se l'utente fa solo una domanda")


CHAT_SYSTEM = """You are Claude, art director of a children's coloring book project, talking with the author in Italian.
You receive the current state of the book and the author's message. Answer briefly in Italian and, when the author
asks for changes, express them as actions:
- edit_page: change title and/or scene of page N (scene in English). Changing the scene of a page that has an image
  also requires regenerate_page for that page.
- regenerate_page: draw page N again.
- add_page / delete_page; update_book: change title, subtitle, author, style_rules or cover_scene.
- generate_all: draw all pages not yet approved. make_cover: draw the cover. write_listing: write the Amazon listing.
- include_page / exclude_page: put page N in the printed book or leave it out (the author decides; only pages with an image can be included).
- discard_image: delete the image of page N (the page goes back to "todo"). Use it only when the author asks to discard or delete an image.
Keep every rule of a good coloring book: original characters only (no copyrighted or trademarked ones),
no text in drawings, content safe for children. If the author asks for something against these rules, explain why and propose an alternative.
Only emit actions the author actually asked for."""


def chat(book: dict, pages: list[dict], history: list[dict], message: str) -> ChatReply:
    lines = [
        f"<book title=\"{book['title']}\" subtitle=\"{book['subtitle']}\" author=\"{book['author']}\" "
        f"age=\"{book['age']}\" language=\"{book['language']}\">",
        f"<style_rules>{book['style_rules']}</style_rules>",
        f"<cover_scene>{book['cover_scene']}</cover_scene>",
        "<pages>",
        *[f"{p['position']}. [{p['status']}{', IN BOOK' if p['in_book'] and p['file'] else ''}"
          f"{', no image' if not p['file'] else ''}] {p['title']}: {p['scene']}" for p in pages],
        "</pages></book>",
        "<recent_conversation>",
        *[f"{h['who']}: {h['text']}" for h in history[-12:]],
        "</recent_conversation>",
        f"<author_message>{message}</author_message>",
    ]
    return ask(CHAT_SYSTEM, "\n".join(lines), ChatReply)
