"""Coloring Book Studio: app web locale per creare libri da colorare da pubblicare su Amazon KDP.

Questo file mette insieme l'app; ogni area ha il suo modulo in app/routers/:
  system (impostazioni, spegnimento) · library (elenco libri)
  production (scheda Produzione) · postproduction (scheda Post-produzione)
  publishing (scheda Amazon) · files (immagini e PDF)
"""
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import lifecycle
from .db import init_db
from .routers import files, library, postproduction, production, publishing, system

BASE = Path(__file__).resolve().parent
init_db()

app = FastAPI(title="Coloring Book Studio", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

for module in (system, library, production, postproduction, publishing, files):
    app.include_router(module.router)


# --- Sicurezza -----------------------------------------------------------------------------

@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Senza login, l'unica difesa da altri siti è accettare solo richieste rivolte a questo computer
    # (blocca il "DNS rebinding", con cui un sito esterno si fa passare per 127.0.0.1).
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    if host not in ("127.0.0.1", "localhost", "::1"):
        return Response("Accesso consentito solo da questo computer.", status_code=403)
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
