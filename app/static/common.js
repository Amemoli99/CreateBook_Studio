// Richieste alle API dell'app: l'header X-Requested-With protegge da richieste di altri siti.
async function api(url, { method = "GET", body, form } = {}) {
  const opts = { method, headers: { "X-Requested-With": "studio" } };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || data.detail || `Errore ${res.status}`);
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    // Nella finestra dell'app (WebKit/WebView2) gli appunti moderni possono mancare: metodo classico.
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  if (btn) { const old = btn.textContent; btn.textContent = "Copiato ✓"; setTimeout(() => (btn.textContent = old), 1500); }
}

// --- Spegnimento automatico -------------------------------------------------------------
// Ogni scheda aperta manda un segno di vita; quando si chiude manda un ultimo "bye".
// Se nessuna scheda si rifà viva entro pochi secondi, l'app si spegne e chiude il terminale.
(function () {
  let closed = false;
  let busy = false;  // ultimo stato noto: l'app sta generando o controllando pagine?
  const ping = () => {
    if (closed) return;
    fetch("/api/ping", { cache: "no-store" }).then((r) => r.json()).then((d) => { busy = !!d.busy; }).catch(() => {});
  };
  ping();
  setInterval(ping, 10000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) ping(); });
  window.addEventListener("pagehide", () => { if (!closed) navigator.sendBeacon("/api/bye"); });

  window.closeApp = async function () {
    // La conferma va chiesta subito, dentro il clic: Safari può bloccarla se arriva dopo un'attesa.
    const msg = busy
      ? "L'app sta ancora lavorando (generazione o controllo di pagine). Se la chiudi ora, le pagine in corso andranno rifatte. Chiudere lo stesso?"
      : "Chiudere l'app? Si chiuderà anche la finestra del terminale.";
    if (!confirm(msg)) return;
    closed = true;
    try {
      // keepalive: la richiesta parte anche se poi la scheda viene chiusa subito.
      await fetch("/api/shutdown", { method: "POST", keepalive: true, headers: { "X-Requested-With": "studio" } });
    } catch (e) { /* già spenta */ }
    // ferma ogni aggiornamento periodico della pagina
    const maxId = setInterval(() => {}, 1000);
    for (let i = 1; i <= maxId; i++) clearInterval(i);
    document.body.innerHTML = `
      <div class="auth"><div class="box" style="text-align:center">
        <div class="logo" style="margin:0 auto 14px;width:52px;height:52px;font-size:28px;border-radius:14px">🖍️</div>
        <h1>App chiusa</h1>
        <p class="muted">Puoi chiudere questa scheda. Per riaprire l'app fai doppio clic su
        <b>avvia.bat</b> (Windows) o <b>avvia.command</b> (Mac).</p>
      </div></div>`;
  };
})();

// Menu laterale del libro: evidenzia la sezione aperta.
window.markSection = function (key) {
  document.querySelectorAll(".phase.active [data-side-sub]").forEach((a) => a.classList.toggle("on", a.dataset.sideSub === key));
};
