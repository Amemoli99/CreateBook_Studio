// Scheda Post-produzione: ordine e ritocco delle pagine, formato, copertina, anteprima e controllo.
const BOOK = window.BOOK_ID;
const $ = (id) => document.getElementById(id);
let post = null;

async function load() {
  post = await api(`/api/books/${BOOK}/post`);
  renderSortable();
  fillLayout();
  fillCover();
}

// --- Sotto-schede -----------------------------------------------------------------------
function showSub(name) {
  document.querySelectorAll("#subtabs button").forEach((b) => b.classList.toggle("on", b.dataset.sub === name));
  document.querySelectorAll("[data-panel]").forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== name));
  history.replaceState(null, "", "#" + name);
  window.markSection(name);
  if (name === "cover") refreshCoverPreview();
  if (name === "check") { runCheck(); $("interior-pdf").src = `/books/${BOOK}/interior.pdf?inline=1&t=${Date.now()}`; }
}
$("subtabs").addEventListener("click", (e) => { const b = e.target.closest("[data-sub]"); if (b) showSub(b.dataset.sub); });

// --- Ordine (trascina e rilascia) ---------------------------------------------------------
let dragId = null;
function renderSortable() {
  $("sortable").innerHTML = post.pages.map((p) => `
    <div class="sort-item ${p.in_book ? "" : "out"} ${current && current.id === p.id ? "selected" : ""}" draggable="true" data-id="${p.id}">
      <div class="thumb">${p.file ? `<img src="/images/${encodeURIComponent(p.file)}" alt="" loading="lazy" draggable="false">` : `<span>senza immagine</span>`}</div>
      <div class="cap"><b>${p.position}</b> ${esc(p.title)}</div>
    </div>`).join("");
}
$("sortable").addEventListener("dragstart", (e) => {
  const item = e.target.closest(".sort-item");
  dragId = item.dataset.id;
  item.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move";
});
$("sortable").addEventListener("dragend", (e) => e.target.closest(".sort-item")?.classList.remove("dragging"));
$("sortable").addEventListener("dragover", (e) => {
  e.preventDefault();
  const over = e.target.closest(".sort-item");
  const dragging = $("sortable").querySelector(".dragging");
  if (!over || !dragging || over === dragging) return;
  const r = over.getBoundingClientRect();
  const after = e.clientX > r.left + r.width / 2;
  over.parentNode.insertBefore(dragging, after ? over.nextSibling : over);
});
$("sortable").addEventListener("drop", async (e) => {
  e.preventDefault();
  const ids = [...$("sortable").querySelectorAll(".sort-item")].map((el) => el.dataset.id);
  $("order-status").textContent = "Salvo l'ordine…";
  try {
    await api(`/api/books/${BOOK}/order`, { method: "POST", body: { ids } });
    $("order-status").textContent = "Ordine salvato ✓";
  } catch (err) { $("order-status").textContent = err.message; }
  await load();
});
$("sortable").addEventListener("click", (e) => {
  const item = e.target.closest(".sort-item");
  if (!item) return;
  const p = post.pages.find((x) => x.id === item.dataset.id);
  if (!p.file) return alert("Questa pagina non ha ancora un'immagine: generala nella Produzione.");
  if (p.busy) return alert("Questa pagina è in lavorazione.");
  openEditor(p);
});

// --- Ritocco ------------------------------------------------------------------------------
let current = null, edits = null, showBefore = false, previewTimer = null, previewUrl = null;
const LABELS = {
  thickness: (v) => (v > 0 ? `+${v} più spesse` : v < 0 ? `${v} più sottili` : "originale"),
  clean: (v) => ["nessuna", "leggera", "forte"][v],
  scale: (v) => `${v}%`,
  threshold: (v) => `${v}`,
};
function openEditor(p) {
  current = p;
  edits = { ...p.edits };
  showBefore = false;
  $("editor-empty").classList.add("hidden");
  $("editor-body").classList.remove("hidden");
  $("ed-title").textContent = `Pagina ${p.position} — ${p.title}`;
  syncControls();
  renderSortable();
  schedulePreview(0);
  if (window.innerWidth < 1100) $("editor").scrollIntoView({ behavior: "smooth" });
}
function syncControls() {
  document.querySelectorAll("[data-edit]").forEach((el) => {
    el.value = edits[el.dataset.edit];
    $("v-" + el.dataset.edit).textContent = LABELS[el.dataset.edit](Number(el.value));
  });
  $("ed-show-after").classList.toggle("on", !showBefore);
  $("ed-show-before").classList.toggle("on", showBefore);
}
document.querySelectorAll("[data-edit]").forEach((el) => el.addEventListener("input", () => {
  edits[el.dataset.edit] = Number(el.value);
  syncControls();
  schedulePreview(250);
}));
$("ed-rotate").onclick = () => { edits.rotate = (edits.rotate + 90) % 360; schedulePreview(0); };
$("ed-flip").onclick = () => { edits.flip = !edits.flip; schedulePreview(0); };
$("ed-defaults").onclick = () => { edits = { ...window.EDITS_DEFAULT }; syncControls(); schedulePreview(0); };
$("ed-cancel").onclick = () => { edits = { ...current.edits }; syncControls(); schedulePreview(0); };
$("ed-show-after").onclick = () => { showBefore = false; syncControls(); schedulePreview(0); };
$("ed-show-before").onclick = () => { showBefore = true; syncControls(); schedulePreview(0); };

function schedulePreview(delay) {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, delay);
}
async function renderPreview() {
  if (!current) return;
  if (showBefore) { $("ed-img").src = `/images/${encodeURIComponent(current.original)}`; return; }
  $("ed-spin").classList.remove("hidden");
  try {
    const res = await fetch(`/api/pages/${current.id}/preview`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "studio" }, body: JSON.stringify(edits),
    });
    if (!res.ok) throw new Error((await res.json()).error);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(await res.blob());
    $("ed-img").src = previewUrl;
  } catch (e) { alert(e.message); }
  $("ed-spin").classList.add("hidden");
}
$("ed-apply").onclick = async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try { await api(`/api/pages/${current.id}/edits`, { method: "POST", body: edits }); } catch (err) { alert(err.message); }
  btn.disabled = false;
  await load();
  current = post.pages.find((p) => p.id === current.id);
  edits = { ...current.edits };
  renderSortable();
};
$("ed-apply-all").onclick = async (e) => {
  const fields = [...document.querySelectorAll(".checks input:checked")].map((i) => i.value);
  if (!fields.length) return alert("Scegli almeno un'impostazione.");
  if (!confirm("Applicare queste impostazioni a tutte le pagine nel libro?")) return;
  const btn = e.currentTarget;
  btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Applico…';
  try {
    const r = await api(`/api/books/${BOOK}/edits`, { method: "POST", body: { edits, fields } });
    alert(`Fatto: ${r.done} pagine aggiornate.`);
  } catch (err) { alert(err.message); }
  btn.disabled = false; btn.textContent = "Applica a tutte";
  await load();
};

// --- Formato e pagine extra ---------------------------------------------------------------
function fillLayout() {
  const f = $("layout-form"), l = post.layout;
  f.trim.value = l.trim;
  for (const k of ["single_sided", "title_page", "copyright_page", "belongs_page", "color_test_page", "page_numbers", "end_page"]) f[k].checked = l[k];
  f.end_text.value = l.end_text;
  const ok = post.page_count >= post.min_pages;
  $("layout-info").innerHTML = `Il libro ha <b>${post.page_count}</b> pagine · dorso ${post.spine_in}"` +
    (ok ? "" : ` · <span style="color:var(--bad)">servono almeno ${post.min_pages} pagine per KDP</span>`);
}
$("layout-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget, body = { trim: f.trim.value, end_text: f.end_text.value };
  for (const k of ["single_sided", "title_page", "copyright_page", "belongs_page", "color_test_page", "page_numbers", "end_page"]) body[k] = f[k].checked;
  try { await api(`/api/books/${BOOK}/layout`, { method: "POST", body }); } catch (err) { return alert(err.message); }
  await load();
  $("layout-info").innerHTML = "Salvato ✓ · " + $("layout-info").innerHTML;
});

// --- Copertina -----------------------------------------------------------------------------
function fillCover() {
  const f = $("cover-form"), d = post.cover_design;
  for (const k of ["accent", "title_color", "band", "title_size", "band_opacity", "back_bg", "back_text"]) f[k].value = d[k];
  for (const k of ["show_subtitle", "show_author", "spine_text"]) f[k].checked = d[k];
  $("v-title-size").textContent = d.title_size;
  $("v-opacity").textContent = Math.round(d.band_opacity * 100) + "%";
  $("spine-note").textContent = post.spine_text_allowed ? "" : "(KDP lo consente da 79 pagine: ora verrà omesso)";
  $("cover-missing").classList.toggle("hidden", post.has_cover);
  $("cover-geo").textContent = `Formato ${post.layout.trim.replace("x", " × ")} in · ${post.page_count} pagine · dorso ${post.spine_in}"`;
}
$("title_size").addEventListener("input", (e) => ($("v-title-size").textContent = e.target.value));
$("band_opacity").addEventListener("input", (e) => ($("v-opacity").textContent = Math.round(e.target.value * 100) + "%"));
$("cover-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.currentTarget;
  const body = {
    accent: f.accent.value, title_color: f.title_color.value, band: f.band.value, title_size: Number(f.title_size.value),
    band_opacity: Number(f.band_opacity.value), back_bg: f.back_bg.value, back_text: f.back_text.value,
    show_subtitle: f.show_subtitle.checked, show_author: f.show_author.checked, spine_text: f.spine_text.checked,
  };
  try { await api(`/api/books/${BOOK}/cover-design`, { method: "POST", body }); } catch (err) { return alert(err.message); }
  await load();
  refreshCoverPreview();
});
function refreshCoverPreview() {
  if (!post || !post.has_cover) { $("cover-pdf").removeAttribute("src"); return; }
  $("cover-pdf").src = `/books/${BOOK}/cover.pdf?inline=1&t=${Date.now()}`;
}

// --- Controllo pre-stampa -----------------------------------------------------------------
const ICON = { error: "✗", warn: "!", info: "i", ok: "✓" };
async function runCheck() {
  $("checks").innerHTML = '<p class="muted small"><span class="spinner"></span> Controllo in corso…</p>';
  try {
    const r = await api(`/api/books/${BOOK}/preflight`);
    const head = r.errors ? `<div class="alert error">${r.errors} problemi da risolvere prima di caricare su KDP.</div>`
      : r.warnings ? `<div class="alert info">Nessun errore bloccante, ${r.warnings} avvisi da guardare.</div>`
      : `<div class="alert ok">Tutto pronto per KDP.</div>`;
    $("checks").innerHTML = head + `<ul class="checklist">${r.checks.map((c) => `
      <li class="${c.level}"><span class="ic">${ICON[c.level]}</span><span><b>${esc(c.area)}${c.page ? ` · pagina ${c.page}` : ""}</b> — ${esc(c.text)}</span></li>`).join("")}</ul>`;
  } catch (err) { $("checks").innerHTML = `<div class="alert error">${esc(err.message)}</div>`; }
}
$("run-check").onclick = runCheck;

load().then(() => {
  const sub = (location.hash || "#pages").slice(1);
  showSub(["pages", "layout", "cover", "check"].includes(sub) ? sub : "pages");
});
// Clic su una sezione nel menu laterale
window.addEventListener("hashchange", () => {
  const sub = location.hash.slice(1);
  if (["pages", "layout", "cover", "check"].includes(sub)) showSub(sub);
});
