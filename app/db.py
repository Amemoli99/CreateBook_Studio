"""Database SQLite: utenti, libri, pagine ed eventi dei due pannelli."""
import json
import sqlite3
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash   TEXT NOT NULL,
  session_version INTEGER NOT NULL DEFAULT 1,
  created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS books (
  id          TEXT PRIMARY KEY,
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  theme       TEXT NOT NULL,
  age         TEXT NOT NULL,
  language    TEXT NOT NULL,
  notes       TEXT NOT NULL DEFAULT '',
  title       TEXT NOT NULL,
  subtitle    TEXT NOT NULL,
  author      TEXT NOT NULL DEFAULT '',
  style_rules TEXT NOT NULL,
  cover_scene TEXT NOT NULL,
  cover_file  TEXT,
  cover_waiting INTEGER NOT NULL DEFAULT 0,
  listing     TEXT,
  layout      TEXT,   -- formato e pagine extra (JSON, scheda Post-produzione)
  cover_design TEXT,  -- grafica della copertina (JSON, scheda Post-produzione)
  publishing  TEXT,   -- prezzi, stato e checklist KDP (JSON, scheda Amazon)
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS pages (
  id         TEXT PRIMARY KEY,
  book_id    TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  position   INTEGER NOT NULL,
  title      TEXT NOT NULL,
  scene      TEXT NOT NULL,
  file       TEXT,
  -- todo | waiting (richiesta manuale in attesa) | generating | reviewing | ok | rejected
  status     TEXT NOT NULL DEFAULT 'todo',
  review     TEXT,
  attempts   INTEGER NOT NULL DEFAULT 0,
  in_book    INTEGER NOT NULL DEFAULT 0,  -- 1 = va nel PDF (lo decidi tu; Claude lo propone)
  original_file TEXT,                      -- immagine come è arrivata (base dei ritocchi)
  edits      TEXT,                          -- ritocchi di post-produzione (JSON)
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS events (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  book_id    TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  panel      TEXT NOT NULL,   -- claude | openai
  who        TEXT NOT NULL,   -- user | claude | openai | system
  text       TEXT NOT NULL,
  image      TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_books_user ON books(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_pages_book ON pages(book_id, position);
CREATE INDEX IF NOT EXISTS idx_events_book ON events(book_id, id);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        # Migrazioni per database creati con versioni precedenti.
        page_cols = {r[1] for r in conn.execute("PRAGMA table_info(pages)")}
        for col in ("original_file", "edits"):
            if col not in page_cols:
                conn.execute(f"ALTER TABLE pages ADD COLUMN {col} TEXT")
        if "in_book" not in page_cols:
            conn.execute("ALTER TABLE pages ADD COLUMN in_book INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE pages SET in_book = 1 WHERE status = 'ok' AND file IS NOT NULL")
        # Pagine rimaste "in lavorazione" perché l'app è stata chiusa a metà: tornano da fare.
        conn.execute("UPDATE pages SET status = 'todo' WHERE status IN ('generating', 'reviewing', 'waiting')")
        book_cols = {r[1] for r in conn.execute("PRAGMA table_info(books)")}
        for col in ("layout", "cover_design", "publishing"):
            if col not in book_cols:
                conn.execute(f"ALTER TABLE books ADD COLUMN {col} TEXT")
        if "cover_waiting" not in book_cols:
            conn.execute("ALTER TABLE books ADD COLUMN cover_waiting INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE books SET cover_waiting = 0")


@contextmanager
def db():
    """Connessione con commit automatico alla fine del blocco."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def one(sql: str, *args):
    with db() as c:
        row = c.execute(sql, args).fetchone()
        return dict(row) if row else None


def all_rows(sql: str, *args) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def execute(sql: str, *args) -> None:
    with db() as c:
        c.execute(sql, args)


# --- Accesso con controllo del proprietario -------------------------------------------------

def owned_book(book_id: str, user_id: int):
    return one("SELECT * FROM books WHERE id = ? AND user_id = ?", book_id, user_id)


def book_pages(book_id: str) -> list[dict]:
    return all_rows("SELECT * FROM pages WHERE book_id = ? ORDER BY position", book_id)


def owned_page(page_id: str, user_id: int):
    page = one("SELECT * FROM pages WHERE id = ?", page_id)
    if page and owned_book(page["book_id"], user_id):
        return page
    return None


BUSY = ("waiting", "generating", "reviewing")


def in_print(page: dict) -> bool:
    """Una pagina va nel libro solo se l'hai inclusa, ha un'immagine e non è in lavorazione."""
    return bool(page["in_book"]) and bool(page["file"]) and page["status"] not in BUSY


def update_page(page_id: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    execute(f"UPDATE pages SET {cols}, updated_at = datetime('now') WHERE id = ?", *fields.values(), page_id)


# --- Eventi dei pannelli ----------------------------------------------------------------------

def log(book_id: str, panel: str, who: str, text: str, image: str | None = None) -> None:
    execute("INSERT INTO events (book_id, panel, who, text, image) VALUES (?, ?, ?, ?, ?)", book_id, panel, who, text, image)


def events_after(book_id: str, after: int) -> list[dict]:
    return all_rows("SELECT * FROM events WHERE book_id = ? AND id > ? ORDER BY id LIMIT 500", book_id, after)


def parse_json(value):
    return json.loads(value) if value else None
