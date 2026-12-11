const BOOK = window.BOOK_ID;
const $ = (id) => document.getElementById(id);
const STATUS = { todo: "Da fare", waiting: "In attesa", generating: "Disegno…", reviewing: "Controllo…", ok: "Approvata", rejected: "Da rivedere" };
const MODES = { codex: "— Codex · abbonamento ChatGPT", manual: "— manuale · ChatGPT", api: "— API OpenAI" };

let lastEvent = 0;
let state = null;
let openPage = null;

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
    if (stick || firstLoad) box.scrollTop = box.scrollHeight;
    lastEvent = Math.max(lastEvent, e.id);
  }
}

function renderPages() {
  const pages = state.pages;
  const done = pages.filter((p) => p.status === "ok").length;
  $("page-stats").textContent = `${done}/${pages.length} approvate`;
  $("progress").style.width = pages.length ? `${(100 * done) / pages.length}%` : "0";
  $("pages").innerHTML = pages.map((p) => `
    <div class="card page" data-id="${p.id}">
      <div class="thumb">${p.file ? `<img src="/images/${encodeURIComponent(p.file)}" alt="" loading="lazy">` : `<span>${p.position}</span>`}</div>
      <div class="meta"><span class="t">${p.position}. ${esc(p.title)}</span>${badge(p.status)}</div>
    </div>`).join("");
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
  $("print-info").textContent = `${pr.drawings} disegni approvati → ${pr.pages} pagine di interni` +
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
  $("pm-approve").classList.toggle("hidden", !p.file || p.status === "ok");
  if (fillInputs) { $("pm-name").value = p.title; $("pm-scene").value = p.scene; }
}
$("pages").addEventListener("click", (e) => {
  const card = e.target.closest(".page");
  if (!card) return;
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
$("pm-approve").onclick = async () => { await api(`/api/pages/${openPage}`, { method: "PATCH", body: { approve: true } }); refresh(); };
$("pm-delete").onclick = async () => {
  if (!confirm("Eliminare questa pagina?")) return;
  await api(`/api/pages/${openPage}`, { method: "DELETE" });
  closeModals(); refresh();
};
$("pm-upload").addEventListener("change", (e) => {
  if (e.target.files[0]) uploadTo(`/api/pages/${openPage}/upload`, e.target.files[0]).catch((err) => alert(err.message));
  e.target.value = "";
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
