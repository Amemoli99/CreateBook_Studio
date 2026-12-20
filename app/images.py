"""Illustrazioni: prompt per OpenAI, chiamata API (modalità automatica) e preparazione per la stampa."""
import base64
import io

from PIL import Image, ImageOps

from .config import IMAGES_DIR, load_settings
from .proc import NO_WINDOW

# Area di stampa di una pagina: 7,5 x 10 pollici a 300 DPI (margini di 0,5" su 8,5 x 11).
PAGE_PX = (2250, 3000)
# Copertina anteriore con abbondanza: 8,625 x 11,25 pollici a 300 DPI.
COVER_PX = (2588, 3375)


def page_prompt(scene: str, style_rules: str, age: str) -> str:
    return f"""Black and white coloring book page for children ({age}).
Scene: {scene}
Consistent style for the whole book: {style_rules}
Requirements: pure black line art on a pure white background. Thick, clean, smooth, uniform outlines.
Closed shapes, large enough to color. No shading, no gray tones, no gradients, no hatching, no color,
no large filled black areas. No text, letters, numbers, signatures or watermarks. No border or frame.
Portrait orientation. Subject centered, filling most of the page, with a white margin all around; nothing cut by the edges."""


def cover_prompt(scene: str, style_rules: str, age: str) -> str:
    return f"""Front cover illustration for a children's coloring book ({age}).
Scene: {scene}
Character design consistent with: {style_rules}
Bright, cheerful, saturated colors, clean cartoon style, high contrast, appealing to parents and kids.
Keep the top 30% of the image simple (sky or plain background) because the title will be added there later.
Absolutely no text, letters, numbers or logos in the image. Full-bleed artwork, no border. Portrait orientation."""


def generate_with_api(prompt: str, user_id: int) -> bytes:
    from openai import OpenAI

    settings = load_settings()
    if not settings["openai_api_key"]:
        raise RuntimeError("Manca la chiave API di OpenAI nelle Impostazioni (oppure passa alla modalità manuale).")
    client = OpenAI(api_key=settings["openai_api_key"])
    result = client.images.generate(
        model=settings["openai_image_model"],
        prompt=prompt,
        size="1024x1536",
        quality="high",
        n=1,
        output_format="png",
        background="opaque",
        safety_identifier=f"user-{user_id}",
    )
    b64 = result.data[0].b64_json if result.data else None
    if not b64:
        raise RuntimeError("OpenAI non ha restituito alcuna immagine.")
    return base64.b64decode(b64)


def _open(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img.load()
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(bg, img)
    return img.convert("RGB")


def prepare_cover(data: bytes, name: str) -> str:
    img = ImageOps.fit(_open(data), COVER_PX, method=Image.Resampling.LANCZOS)
    img.save(IMAGES_DIR / name, "PNG", optimize=True, dpi=(300, 300))
    return name


def delete(name: str | None) -> None:
    if name:
        (IMAGES_DIR / name).unlink(missing_ok=True)


# --- Codex CLI: immagini con l'abbonamento ChatGPT --------------------------------------------

class CodexError(Exception):
    pass


class CodexBlocked(CodexError):
    """Codex non può generare immagini per questo account (piano, limite, login): inutile riprovare subito."""


_NO_IMAGE_TOOL = ("no image generation tool", "image generation tool is not available", "image_gen tool is not available",
                  "image generation is not available", "don't have access to an image", "do not have access to an image",
                  "don't have an image generation", "do not have an image generation", "cannot generate images",
                  "can't generate images", "unable to generate images", "no image_gen")
_LIMIT = ("usage limit", "rate limit", "limit reached", "reached your limit", "quota", "too many requests")
_LOGIN = ("not logged in", "please log in", "please login", "codex login", "unauthorized", "401", "sign in again")


def explain_codex(text: str) -> CodexError:
    """Traduce la risposta di Codex in un messaggio chiaro."""
    low = text.lower()
    if any(k in low for k in _NO_IMAGE_TOOL):
        return CodexBlocked(
            "Con il tuo account ChatGPT, Codex non ha lo strumento per generare immagini (succede di solito con il "
            "piano gratuito). Nelle Impostazioni scegli la modalità «Manuale» (copi il prompt in ChatGPT) oppure usa "
            "un piano che include le immagini in Codex, come ChatGPT Plus.")
    if any(k in low for k in _LIMIT):
        return CodexBlocked(
            "Hai raggiunto il limite di utilizzo di Codex del tuo piano ChatGPT. Riprova più tardi, oppure nel "
            "frattempo usa la modalità «Manuale» nelle Impostazioni.")
    if any(k in low for k in _LOGIN):
        return CodexBlocked("Codex non è collegato: apri un terminale, lancia `codex login` e accedi con ChatGPT.")
    tail = text.strip()[-500:]
    return CodexError("Codex non ha prodotto un'immagine." + (f" Risposta di Codex: {tail}" if tail else ""))


def codex_path() -> str | None:
    import shutil
    return shutil.which(load_settings()["codex_bin"] or "codex")


def generate_with_codex(prompt: str, timeout: int = 600) -> bytes:
    """Fa generare l'immagine a Codex CLI (login ChatGPT) con il suo strumento integrato image_gen."""
    import os
    import subprocess
    import tempfile
    import time
    from pathlib import Path

    exe = codex_path()
    if not exe:
        raise CodexError("Codex CLI non trovato. Installalo e fai il login con `codex login` (vedi README).")

    started = time.time()
    with tempfile.TemporaryDirectory(prefix="codex-img-") as work:
        instruction = (
            "Use your built-in image_gen tool to generate exactly ONE image, portrait orientation (1024x1536), "
            "from the prompt below. Do not write code, do not use any other tool to draw. "
            "When the image is ready, copy the generated file into the current directory as output.png, then stop.\n\n"
            f"PROMPT:\n{prompt}"
        )
        try:
            proc = subprocess.run(
                [exe, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "workspace-write",
                 "-C", work, "-o", str(Path(work) / "risposta.txt"), "-"],
                input=instruction, capture_output=True, text=True, encoding="utf-8", timeout=timeout, cwd=work, **NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            raise CodexError("Codex non ha finito in tempo.")

        out = Path(work) / "output.png"
        if not out.exists():
            # Se Codex non ha copiato il file, prendi l'immagine più recente che ha generato.
            home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "generated_images"
            candidates = [p for p in home.rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                          and p.stat().st_mtime >= started - 1] if home.exists() else []
            if not candidates:
                last = Path(work) / "risposta.txt"
                answer = last.read_text(encoding="utf-8", errors="replace") if last.exists() else ""
                raise explain_codex("\n".join([answer, proc.stdout or "", proc.stderr or ""]))
            out = max(candidates, key=lambda p: p.stat().st_mtime)
        return out.read_bytes()


def generate(prompt: str, user_id: int) -> bytes:
    """Genera con la modalità scelta nelle Impostazioni (codex o api)."""
    mode = load_settings()["openai_mode"]
    if mode == "codex":
        return generate_with_codex(prompt)
    if mode == "api":
        return generate_with_api(prompt, user_id)
    raise RuntimeError("In modalità manuale le immagini si caricano dal pannello OpenAI.")


def check_codex() -> tuple[bool, str]:
    import subprocess
    exe = codex_path()
    if not exe:
        return False, "Codex CLI non è installato o non è nel PATH."
    try:
        r = subprocess.run([exe, "login", "status"], capture_output=True, text=True, timeout=30, **NO_WINDOW)
        status = (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    ok = r.returncode == 0 and "not logged in" not in status.lower()
    return ok, status or ("Collegato" if ok else "Non collegato")
