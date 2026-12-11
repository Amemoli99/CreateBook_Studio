// Richieste alle API dell'app: l'header X-Requested-With protegge da richieste di altri siti.
async function api(url, { method = "GET", body, form } = {}) {
  const opts = { method, headers: { "X-Requested-With": "studio" } };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (res.status === 401) { location.href = "/login"; throw new Error("Sessione scaduta"); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || data.detail || `Errore ${res.status}`);
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function copyText(text, btn) {
  await navigator.clipboard.writeText(text);
  if (btn) { const old = btn.textContent; btn.textContent = "Copiato ✓"; setTimeout(() => (btn.textContent = old), 1500); }
}
