"""Coloring Book Studio: app web locale per creare libri da colorare da pubblicare su Amazon KDP.

Questo file mette insieme l'app; ogni area ha il suo modulo in app/routers/:
  auth (accesso) · system (impostazioni, spegnimento) · library (elenco libri)
  production (scheda Produzione) · postproduction (scheda Post-produzione)
  publishing (scheda Amazon) · files (immagini e PDF)
"""
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import lifecycle
from .config import session_secret
from .db import init_db
from .routers import auth, files, library, postproduction, production, publishing, system
from .web import NotLoggedIn

BASE = Path(__file__).resolve().parent
init_db()

app = FastAPI(title="Coloring Book Studio", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret(),
    session_cookie="studio_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
    https_only=False,  # l'app gira in locale su http://127.0.0.1
)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

for module in (auth, system, library, production, postproduction, publishing, files):
    app.include_router(module.router)


# --- Sicurezza -----------------------------------------------------------------------------

@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    if path == "/api/bye":
        # Ultimo messaggio di una scheda che si chiude (navigator.sendBeacon non può mettere header):
        # accettato solo se arriva da una pagina dell'app stessa.
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        if urlparse(origin).hostname in ("127.0.0.1", "localhost"):
            lifecycle.bye()
        return Response(status_code=204)
    # Le API che modificano dati accettano solo richieste fatte dalla nostra pagina (anti-CSRF).
    if path.startswith("/api/") and request.method != "GET":
        if request.headers.get("x-requested-with") != "studio":
            return JSONResponse({"error": "Richiesta non consentita."}, status_code=403)
    if not path.startswith("/static/"):
        lifecycle.seen()
    long_request = path.startswith("/api/") and request.method != "GET"
    if long_request:
        lifecycle.begin_request()
    try:
        response = await call_next(request)
    finally:
        if long_request:
            lifecycle.end_request()
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.exception_handler(NotLoggedIn)
async def not_logged_in(request: Request, _exc: NotLoggedIn):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": "Sessione scaduta, rientra."}, status_code=401)
    return RedirectResponse("/login", status_code=303)

