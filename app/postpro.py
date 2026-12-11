"""
Post-produzione delle illustrazioni.

L'immagine arrivata dal disegnatore resta salvata com'è (original_file); la versione
che va in stampa (file) si ottiene sempre dall'originale applicando i ritocchi,
quindi ogni modifica si può cambiare o annullare senza perdere qualità.
"""
import io
import json
import uuid

from PIL import Image, ImageFilter, ImageOps

from .config import IMAGES_DIR
from .db import update_page

# Area di stampa di riferimento: 7,5 x 10 pollici a 300 DPI.
PAGE_PX = (2250, 3000)

EDITS_DEFAULT = {
    "thickness": 0,   # -2..+3: assottiglia / ispessisce le linee
    "clean": 0,       # 0..2: rimuove puntini e sbavature
    "scale": 100,     # 70..100: dimensione del disegno nella pagina (%)
    "threshold": 165, # 100..230: soglia bianco/nero
    "rotate": 0,      # 0, 90, 180, 270
    "flip": False,    # specchia orizzontalmente
}


def edits_of(page: dict) -> dict:
    data = json.loads(page["edits"]) if page.get("edits") else {}
    merged = {**EDITS_DEFAULT, **{k: v for k, v in data.items() if k in EDITS_DEFAULT}}
    return clamp(merged)


def clamp(e: dict) -> dict:
    return {
        "thickness": max(-2, min(3, int(e["thickness"]))),
        "clean": max(0, min(2, int(e["clean"]))),
        "scale": max(70, min(100, int(e["scale"]))),
        "threshold": max(100, min(230, int(e["threshold"]))),
        "rotate": int(e["rotate"]) % 360 // 90 * 90,
        "flip": bool(e["flip"]),
    }


def _to_gray(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img.load()
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P", "PA"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(bg, img)
    return img.convert("L")


def render(original: Image.Image, edits: dict, size: tuple[int, int] = PAGE_PX) -> Image.Image:
    """Applica i ritocchi e restituisce la pagina in bianco e nero puro (modo "1")."""
    e = clamp(edits)
    img = original.convert("L")
    if e["rotate"]:
        img = img.rotate(-e["rotate"], expand=True, fillcolor=255)
    if e["flip"]:
        img = ImageOps.mirror(img)

    box = (round(size[0] * e["scale"] / 100), round(size[1] * e["scale"] / 100))
    img = ImageOps.contain(img, box, method=Image.Resampling.LANCZOS)

    # Spessore: il filtro "minimo" allarga il nero, il "massimo" lo restringe.
    # La forza è proporzionale alla risoluzione, così l'anteprima piccola somiglia alla stampa.
    k = max(1, round(size[0] / 2250 * 2))
    if e["thickness"] > 0:
        img = img.filter(ImageFilter.MinFilter(2 * e["thickness"] * k + 1))
    elif e["thickness"] < 0:
        img = img.filter(ImageFilter.MaxFilter(2 * -e["thickness"] * k + 1))

    t = e["threshold"]
    img = img.point(lambda v: 255 if v > t else 0)
    if e["clean"]:
        img = img.filter(ImageFilter.MedianFilter(3 if e["clean"] == 1 else 5)).point(lambda v: 255 if v > 127 else 0)

    page = Image.new("L", size, 255)
    page.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    return page.convert("1")


def load_original(page: dict) -> Image.Image:
    name = page.get("original_file") or page["file"]
    return Image.open(IMAGES_DIR / name).convert("L")


def store_new_image(page_id: str, data: bytes) -> tuple[str, str]:
    """Salva l'immagine appena arrivata come originale e ne ricava la pagina da stampare."""
    tag = uuid.uuid4().hex[:8]
    original = _to_gray(data)
    orig_name = f"orig-{page_id}-{tag}.png"
    original.save(IMAGES_DIR / orig_name, "PNG", optimize=True)
    file_name = f"page-{page_id}-{tag}.png"
    render(original, EDITS_DEFAULT).save(IMAGES_DIR / file_name, "PNG", optimize=True, dpi=(300, 300))
    return orig_name, file_name


def apply_edits(page: dict, edits: dict) -> str:
    """Rigenera la pagina da stampare con i nuovi ritocchi; ritorna il nuovo nome file."""
    e = clamp({**EDITS_DEFAULT, **edits})
    original = load_original(page)
    name = f"page-{page['id']}-{uuid.uuid4().hex[:8]}.png"
    render(original, e).save(IMAGES_DIR / name, "PNG", optimize=True, dpi=(300, 300))
    old = page["file"]
    fields = {"file": name, "edits": json.dumps(e)}
    if not page.get("original_file"):
        fields["original_file"] = old  # pagine create prima della post-produzione: l'originale è la versione attuale
    update_page(page["id"], **fields)
    if old and old != (page.get("original_file") or old):
        (IMAGES_DIR / old).unlink(missing_ok=True)
    return name


def preview_png(page: dict, edits: dict, height: int = 1000) -> bytes:
    width = round(height * PAGE_PX[0] / PAGE_PX[1])
    img = render(load_original(page), {**EDITS_DEFAULT, **edits}, size=(width, height))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def delete_files(page: dict) -> None:
    for name in {page.get("file"), page.get("original_file")}:
        if name:
            (IMAGES_DIR / name).unlink(missing_ok=True)
