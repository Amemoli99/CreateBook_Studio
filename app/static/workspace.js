const BOOK = window.BOOK_ID;
const $ = (id) => document.getElementById(id);
const STATUS = { todo: "Da fare", waiting: "In attesa", generating: "Disegno…", reviewing: "Controllo…", ok: "OK Claude", rejected: "Da rivedere" };
const MODES = { codex: "— Codex · abbonamento ChatGPT", manual: "— manuale · ChatGPT", api: "— API OpenAI" };

let lastEvent = 0;
let state = null;
let openPage = null;
let filter = "all";
let selecting = false;
const selected = new Set();

const FILTERS = {
  all: () => true,
  in: (p) => p.in_print,
  out: (p) => p.file && !p.in_print,
  rejected: (p) => p.status === "rejected",
  empty: (p) => !p.file,
};

function badge(status) {
  const busy = status === "generating" || status === "reviewing";
  return `<span class="badge ${status}">${busy ? '<span class="spinner" style="width:9px;height:9px"></span>' : ""}${STATUS[status] || status}</span>`;
}

function time(ts) { return (ts || "").slice(11, 16); }

let firstLoad = true;
function addEvents(events) {
  for (const e of events) {
    const box = $(e.panel === "openai" ? "openai-log" : "claude-log");
    const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    const who = { user: "tu", claude: "claude", openai: "openai", system: "·" }[e.who] || e.who;
    const div = document.createElement("div");
    div.className = `line ${e.who}`;
    div.innerHTML = `<span class="time">${time(e.created_at)}</span><span class="who">${esc(who)}</span>${esc(e.text)}` +
      (e.image ? `<img src="/images/${encodeURIComponent(e.image)}" alt="" loading="lazy">` : "");
    box.appendChild(div);
    if (stick || firstLoad) {
      box.scrollTop = box.scrollHeight;
      // le immagini caricate dopo allungano il pannello: resta in fondo
      div.querySelector("img")?.addEventListener("load", () => { box.scrollTop = box.scrollHeight; });
    }
    lastEvent = Math.max(lastEvent, e.id);
  }
}

function renderPages() {
  const pages = state.pages;
  const inBook = pages.filter((p) => p.in_print).length;
  const approved = pages.filter((p) => p.status === "ok").length;
  $("page-stats").textContent = `${inBook} nel libro · ${approved}/${pages.length} approvate da Claude`;
  $("progress").style.width = pages.length ? `${(100 * inBook) / pages.length}%` : "0";
  for (const id of [...selected]) if (!pages.some((p) => p.id === id)) selected.delete(id);
  $("bulk-count").textContent = `${selected.size} selezionate`;

  const shown = pages.filter(FILTERS[filter]);
  const busy = (p) => ["waiting", "generating", "reviewing"].includes(p.status);
  $("pages").innerHTML = shown.length ? shown.map((p) => `
    <div class="card page ${p.file && !p.in_print ? "out" : ""} ${selected.has(p.id) ? "selected" : ""}" data-id="${p.id}">
      <span class="pick">${selected.has(p.id) ? "✓" : ""}</span>
      ${p.file && !p.in_print ? '<span class="out-label">fuori dal libro</span>' : ""}
      <div class="thumb">${p.file ? `<img src="/images/${encodeURIComponent(p.file)}" alt="" loading="lazy">` : `<span>${p.position}</span>`}</div>
      <div class="meta">
        <span class="t">${p.position}. ${esc(p.title)}</span>
        <div class="row2">${badge(p.status)}
          <button class="inbook ${p.in_print ? "on" : ""}" data-inbook="${p.id}" ${!p.file || busy(p) ? "disabled" : ""}
            title="${p.file ? "Metti o togli dal libro" : "Nessuna immagine"}">${p.in_print ? "✓ Nel libro" : "Nel libro"}</button>
        </div>
      </div>
    </div>`).join("") : `<p class="muted small">Nessuna pagina in questo filtro.</p>`;
}

function renderBook() {
  const b = state.book;
  $("book-title").textContent = b.title;
  $("book-subtitle").textContent = b.subtitle;
  document.title = `${b.title} · Coloring Book Studio`;
  $("mode-label").textContent = MODES[state.mode] || "";
  $("btn-generate").classList.toggle("hidden", state.running);
  $("btn-stop").classList.toggle("hidden", !state.running && !state.pending);

  const pr = state.print;
  const okPrint = pr.pages >= pr.min_pages;
  $("print-info").textContent = `Nel PDF: ${pr.drawings} disegni (quelli con «Nel libro») → ${pr.pages} pagine di interni` +
    (okPrint ? " (ok per KDP)." : ` — servono almeno ${pr.min_pages} pagine per KDP.`);
  $("dl-interior").classList.toggle("hidden", !okPrint);
  $("dl-cover").classList.toggle("hidden", !b.cover_file);
  $("cover-box").innerHTML = b.cover_file
    ? `<img src="/images/${encodeURIComponent(b.cover_file)}" alt="Copertina" style="max-width:240px;border-radius:10px;cursor:zoom-in" data-zoom>`
    : `<span class="muted small">Non ancora generata.</span>`;

  const l = b.listing;
  if (l) {
    $("listing-box").innerHTML = `
      <label>Scheda Amazon</label>
      <div class="field copybox"><input readonly value="${esc(l.title)}"><button class="btn sm" data-copy="${esc(l.title)}">Copia</button></div>
      <div class="field copybox"><input readonly value="${esc(l.subtitle)}"><button class="btn sm" data-copy="${esc(l.subtitle)}">Copia</button></div>
      <div class="field"><div style="display:flex;align-items:center;margin-bottom:6px"><span class="muted small" style="flex:1">Descrizione</span>
        <button class="btn sm" data-copy="${esc(l.description)}">Copia HTML</button></div><div class="desc">${l.description}</div></div>
      <div class="field"><span class="muted small">Parole chiave (7 caselle KDP)</span><div class="kw" style="margin-top:6px">${l.keywords.map((k) => `<span>${esc(k)}</span>`).join("")}</div></div>
      <div class="field"><span class="muted small">Categorie consigliate</span><ul class="small" style="margin:6px 0">${l.categories.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></div>
      <p class="small"><span class="muted">Età di lettura:</span> ${esc(l.reading_age)}</p>
      <ul class="small muted">${l.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
  }

  const pending = state.pending;
  $("pending").classList.toggle("hidden", !pending);
  if (pending) {
    $("pending-label").textContent = `Richiesta di Claude: ${pending.label}`;
    $("pending-prompt").textContent = pending.prompt;
  }
}

async function refresh() {
  try {
    state = await api(`/api/books/${BOOK}/state?after=${lastEvent}`);
    addEvents(state.events);
    firstLoad = false;
    renderBook();
    renderPages();
    if (openPage) fillPageModal(state.pages.find((p) => p.id === openPage), false);
  } catch (e) { console.error(e); }
}

// --- Chat con Claude --------------------------------------------------------------------
$("chat").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("chat-input");
  const message = input.value.trim();
  if (!message) return;
  input.value = "";
  $("claude-typing").classList.remove("hidden");
  const poll = setInterval(refresh, 1500);
  try { await api(`/api/books/${BOOK}/chat`, { method: "POST", body: { message } }); }
  catch (err) { alert(err.message); }
  clearInterval(poll);
  $("claude-typing").classList.add("hidden");
  refresh();
});
$("chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("chat").requestSubmit(); }
});

// --- Azioni principali ------------------------------------------------------------------
async function action(btn, url, body) {
  btn.disabled = true;
  try { await api(url, { method: "POST", body: body || {} }); } catch (e) { alert(e.message); }
  btn.disabled = false;
  refresh();
}
$("btn-generate").onclick = (e) => action(e.currentTarget, `/api/books/${BOOK}/generate`);
$("btn-stop").onclick = (e) => action(e.currentTarget, `/api/books/${BOOK}/stop`);
$("btn-cover").onclick = (e) => action(e.currentTarget, `/api/books/${BOOK}/cover`);
$("btn-listing").onclick = async (e) => {
  const btn = e.currentTarget;
  btn.innerHTML = '<span class="spinner"></span> Claude scrive…';
  const poll = setInterval(refresh, 1500);
  await action(btn, `/api/books/${BOOK}/listing`);
  clearInterval(poll);
  btn.textContent = "Scheda Amazon";
};
$("btn-add").onclick = async () => {
  const title = prompt("Nome della nuova pagina:");
  if (!title) return;
  const scene = prompt("Descrivi la scena (anche in italiano; puoi chiedere a Claude di migliorarla):");
  if (!scene) return;
  await api(`/api/books/${BOOK}/pages`, { method: "POST", body: { title, scene } }).catch((e) => alert(e.message));
  refresh();
};
// --- Caricamento immagini (modalità manuale) --------------------------------------------
async function uploadTo(url, file) {
  const form = new FormData();
  form.append("file", file);
  await api(url, { method: "POST", form });
  refresh();
}
function pendingUploadUrl() {
  const p = state.pending;
  return p.kind === "cover" ? `/api/books/${BOOK}/cover/upload` : `/api/pages/${p.id}/upload`;
}
const drop = $("drop");
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault(); drop.classList.remove("over");
  if (e.dataTransfer.files[0]) uploadTo(pendingUploadUrl(), e.dataTransfer.files[0]).catch((err) => alert(err.message));
});
$("drop-input").addEventListener("change", (e) => {
  if (e.target.files[0]) uploadTo(pendingUploadUrl(), e.target.files[0]).catch((err) => alert(err.message));
  e.target.value = "";
});
$("pending-copy").onclick = (e) => copyText(state.pending.prompt, e.currentTarget);

// --- Dettaglio pagina -------------------------------------------------------------------
function fillPageModal(p, fillInputs = true) {
  if (!p) { closeModals(); return; }
  $("pm-img").innerHTML = p.file ? `<img src="/images/${encodeURIComponent(p.file)}" alt="">` : `<span class="muted">Nessuna immagine</span>`;
  $("pm-title").textContent = `Pagina ${p.position}`;
  $("pm-badge").innerHTML = badge(p.status);
  const problems = (p.review && !p.review.ok && p.review.problems) || [];
  $("pm-problems").innerHTML = problems.map((x) => `<li>${esc(x)}</li>`).join("");
  const busy = ["waiting", "generating", "reviewing"].includes(p.status);
  $("pm-inbook").checked = p.in_print;
  $("pm-inbook").disabled = !p.file || busy;
  $("pm-inbook-wrap").style.opacity = !p.file || busy ? ".5" : "1";
  $("pm-discard").classList.toggle("hidden", !p.file || busy);
  $("pm-claude").textContent = !p.review ? "" : p.review.ok ? "Claude l'ha approvata." : "Claude l'ha scartata: puoi comunque metterla nel libro.";
  if (fillInputs) { $("pm-name").value = p.title; $("pm-scene").value = p.scene; }
}
$("pages").addEventListener("click", async (e) => {
  const toggle = e.target.closest("[data-inbook]");
  if (toggle) {
    const p = state.pages.find((x) => x.id === toggle.dataset.inbook);
    toggle.disabled = true;
    await api(`/api/pages/${p.id}`, { method: "PATCH", body: { in_book: !p.in_print } }).catch((err) => alert(err.message));
    return refresh();
  }
  const card = e.target.closest(".page");
  if (!card) return;
  if (selecting) {
    selected.has(card.dataset.id) ? selected.delete(card.dataset.id) : selected.add(card.dataset.id);
    return renderPages();
  }
  openPage = card.dataset.id;
  fillPageModal(state.pages.find((p) => p.id === openPage));
  $("page-modal").classList.remove("hidden");
});
async function savePage() {
  await api(`/api/pages/${openPage}`, { method: "PATCH", body: { title: $("pm-name").value, scene: $("pm-scene").value } });
}
$("pm-save").onclick = async () => { await savePage().catch((e) => alert(e.message)); refresh(); };
$("pm-regen").onclick = async () => {
  try { await savePage(); await api(`/api/pages/${openPage}/regenerate`, { method: "POST" }); } catch (e) { alert(e.message); }
  refresh();
};
$("pm-inbook").addEventListener("change", async (e) => {
  await api(`/api/pages/${openPage}`, { method: "PATCH", body: { in_book: e.target.checked } }).catch((err) => alert(err.message));
  refresh();
});
$("pm-discard").onclick = async () => {
  if (!confirm("Scartare questa immagine? Verrà eliminata definitivamente e la pagina tornerà da fare.")) return;
  await api(`/api/pages/${openPage}/discard`, { method: "POST" }).catch((err) => alert(err.message));
  refresh();
};
$("pm-delete").onclick = async () => {
  if (!confirm("Eliminare la pagina intera (scena e immagine)?")) return;
  await api(`/api/pages/${openPage}`, { method: "DELETE" });
  closeModals(); refresh();
};
$("pm-upload").addEventListener("change", (e) => {
  if (e.target.files[0]) uploadTo(`/api/pages/${openPage}/upload`, e.target.files[0]).catch((err) => alert(err.message));
  e.target.value = "";
});

// --- Filtri e selezione multipla -------------------------------------------------------
$("filters").addEventListener("click", (e) => {
  const b = e.target.closest("[data-f]");
  if (!b) return;
  filter = b.dataset.f;
  document.querySelectorAll("#filters button").forEach((x) => x.classList.toggle("on", x === b));
  renderPages();
});
$("btn-select").onclick = () => {
  selecting = !selecting;
  selected.clear();
  $("pages").classList.toggle("selecting", selecting);
  $("bulkbar").classList.toggle("hidden", !selecting);
  $("btn-select").textContent = selecting ? "Fine selezione" : "Seleziona";
  renderPages();
};
const BULK_CONFIRM = {
  discard: (n) => `Scartare le immagini di ${n} pagine? Verranno eliminate definitivamente.`,
  delete: (n) => `Eliminare ${n} pagine intere (scene e immagini)?`,
};
$("bulkbar").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-bulk]");
  if (!b) return;
  const action = b.dataset.bulk;
  if (action === "all" || action === "none") {
    selected.clear();
    if (action === "all") state.pages.filter(FILTERS[filter]).forEach((p) => selected.add(p.id));
    return renderPages();
  }
  if (!selected.size) return alert("Seleziona prima qualche pagina.");
  if (BULK_CONFIRM[action] && !confirm(BULK_CONFIRM[action](selected.size))) return;
  b.disabled = true;
  try {
    const r = await api(`/api/books/${BOOK}/bulk`, { method: "POST", body: { ids: [...selected], action } });
    if (r.skipped) alert(`${r.done} fatte, ${r.skipped} saltate (senza immagine o in lavorazione).`);
    selected.clear();
  } catch (err) { alert(err.message); }
  b.disabled = false;
  refresh();
});

// --- Dati del libro ---------------------------------------------------------------------
$("btn-edit").onclick = () => {
  const f = $("book-form");
  for (const k of ["title", "subtitle", "author", "style_rules", "cover_scene"]) f.elements[k].value = state.book[k] || "";
  $("book-modal").classList.remove("hidden");
};
$("book-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget, body = {};
  for (const k of ["title", "subtitle", "author", "style_rules", "cover_scene"]) body[k] = f.elements[k].value;
  await api(`/api/books/${BOOK}`, { method: "PATCH", body }).catch((err) => alert(err.message));
  closeModals(); refresh();
});
$("book-delete").onclick = async () => {
  if (!confirm("Eliminare definitivamente il libro con tutte le immagini?")) return;
  await api(`/api/books/${BOOK}`, { method: "DELETE" });
  location.href = "/";
};

// --- Varie ------------------------------------------------------------------------------
function closeModals() {
  openPage = null;
  document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));
}
document.addEventListener("click", (e) => {
  if (e.target.matches("[data-close]") || e.target.classList.contains("modal")) closeModals();
  const copy = e.target.closest("[data-copy]");
  if (copy) copyText(copy.dataset.copy, copy);
  const img = e.target.closest(".line img, [data-zoom]");
  if (img) { $("lightbox").querySelector("img").src = img.src; $("lightbox").classList.remove("hidden"); }
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModals(); });

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 2500);
