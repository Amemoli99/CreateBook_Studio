// Scheda Amazon: scheda prodotto, prezzi e guadagno, checklist KDP, stato della pubblicazione.
const BOOK = window.BOOK_ID;
const $ = (id) => document.getElementById(id);
let st = null;

async function load() {
  st = await api(`/api/books/${BOOK}/publishing`);
  renderBanner();
  fillListing();
  renderPrices();
  renderChecklist();
  fillStatus();
}

function showSub(name) {
  document.querySelectorAll("#subtabs button").forEach((b) => b.classList.toggle("on", b.dataset.sub === name));
  document.querySelectorAll("[data-panel]").forEach((p) => p.classList.toggle("hidden", p.dataset.panel !== name));
  history.replaceState(null, "", "#" + name);
  window.markSection(name);
}
$("subtabs").addEventListener("click", (e) => { const b = e.target.closest("[data-sub]"); if (b) showSub(b.dataset.sub); });

function renderBanner() {
  const p = st.preflight;
  const link = `<a href="/books/${BOOK}/post-produzione#check">controllo pre-stampa</a>`;
  $("preflight-banner").innerHTML = p.errors
    ? `<span style="color:var(--bad)">✗ ${p.errors} problemi</span> da risolvere prima del caricamento — vedi il ${link}.`
    : p.warnings ? `<span style="color:var(--warn)">!</span> Nessun errore bloccante, ${p.warnings} avvisi — vedi il ${link}.`
    : `<span style="color:var(--ok)">✓</span> Il libro ha passato il ${link}.`;
}

// --- Scheda prodotto ----------------------------------------------------------------------
function fillListing() {
  const l = st.listing || { description: "", keywords: [], categories: [], reading_age: "", tips: [] };
  $("listing-empty").classList.toggle("hidden", !!st.listing);
  $("l-title").value = st.book.title;
  $("l-subtitle").value = st.book.subtitle;
  $("l-author").value = st.book.author;
  $("l-desc").value = l.description;
  $("l-age").value = l.reading_age || "";
  $("kw-grid").innerHTML = Array.from({ length: 7 }, (_, i) =>
    `<div class="kw-in"><input maxlength="50" data-kw value="${esc(l.keywords[i] || "")}" placeholder="Parola chiave ${i + 1}"><span class="count"></span></div>`).join("");
  $("cat-grid").innerHTML = Array.from({ length: 3 }, (_, i) =>
    `<input data-cat value="${esc(l.categories[i] || "")}" placeholder="Categoria ${i + 1}">`).join("");
  $("tips").innerHTML = l.tips && l.tips.length ? `<h3 style="margin-bottom:6px">Consigli di Claude</h3><ul class="small muted">${l.tips.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : "";
  updateCounts();
}
function updateCounts() {
  const total = $("l-title").value.length + $("l-subtitle").value.length;
  $("c-title").textContent = `titolo + sottotitolo: ${total}/200`;
  $("c-title").classList.toggle("over", total > 200);
  const d = $("l-desc").value.length;
  $("c-desc").textContent = `${d}/4000`;
  $("c-desc").classList.toggle("over", d > 4000);
  document.querySelectorAll(".kw-in").forEach((w) => { w.querySelector(".count").textContent = w.querySelector("input").value.length; });
  // Anteprima: mostra solo i tag ammessi da KDP
  $("desc-preview").innerHTML = esc($("l-desc").value).replace(/&lt;(\/?)(b|i|br|ul|li|p)\s*\/?&gt;/gi, "<$1$2>");
}
$("listing-form").addEventListener("input", updateCounts);
$("listing-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {
    title: $("l-title").value, subtitle: $("l-subtitle").value, author: $("l-author").value,
    description: $("l-desc").value, reading_age: $("l-age").value,
    keywords: [...document.querySelectorAll("[data-kw]")].map((i) => i.value).filter((v) => v.trim()),
    categories: [...document.querySelectorAll("[data-cat]")].map((i) => i.value).filter((v) => v.trim()),
  };
  try { await api(`/api/books/${BOOK}/listing`, { method: "PUT", body }); } catch (err) { return alert(err.message); }
  $("listing-saved").textContent = "Salvata ✓";
  document.getElementById("book-title").textContent = body.title;
  document.getElementById("book-subtitle").textContent = body.subtitle;
  await load();
});
$("gen-listing").onclick = async (e) => {
  if (st.listing && !confirm("Claude riscriverà descrizione, parole chiave e categorie. Le tue modifiche andranno perse. Continuare?")) return;
  const btn = e.currentTarget;
  btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Claude scrive…';
  try { await api(`/api/books/${BOOK}/listing`, { method: "POST" }); } catch (err) { alert(err.message); }
  btn.disabled = false; btn.textContent = "✦ Scrivi con Claude";
  await load();
};

// --- Prezzi -------------------------------------------------------------------------------
function money(sym, v) { return v == null || isNaN(v) ? "—" : `${sym}${v.toFixed(2)}`; }
function renderPrices() {
  $("marketplace").value = st.publishing.marketplace;
  $("rate").value = st.publishing.royalty_rate;
  $("prices-info").textContent = `Il libro ha ${st.page_count} pagine: il costo di stampa dipende dal numero di pagine.`;
  $("prices-body").innerHTML = st.pricing.map((r) => `
    <tr data-mk="${r.marketplace}" data-vat="${r.vat}" data-sym="${r.symbol}" class="${r.marketplace === st.publishing.marketplace ? "main" : ""}">
      <td>${esc(r.label)}${r.vat ? ` <span class="muted small">IVA ${(r.vat * 100).toFixed(1).replace(".0", "")}%</span>` : ""}</td>
      <td><div class="money"><span>${r.symbol}</span><input type="number" step="0.01" min="0" data-price value="${r.price ?? ""}"></div></td>
      <td><div class="money"><span>${r.symbol}</span><input type="number" step="0.01" min="0" data-cost value="${r.cost_is_estimate ? "" : r.cost}" placeholder="${r.cost.toFixed(2)}" title="${r.cost_is_estimate ? "Stima: inserisci il costo mostrato da KDP" : ""}"></div>
        ${r.cost_is_estimate ? '<span class="muted small">stima</span>' : ""}</td>
      <td data-min></td><td data-royalty></td>
    </tr>`).join("");
  computePrices();
}
function computePrices() {
  const rate = Number($("rate").value) / 100;
  document.querySelectorAll("#prices-body tr").forEach((tr) => {
    const vat = Number(tr.dataset.vat), sym = tr.dataset.sym;
    const costIn = tr.querySelector("[data-cost]");
    const cost = Number(costIn.value || costIn.placeholder);
    const price = tr.querySelector("[data-price]").value === "" ? null : Number(tr.querySelector("[data-price]").value);
    const min = rate ? cost / rate * (1 + vat) : null;
    tr.querySelector("[data-min]").textContent = money(sym, min);
    const roy = price == null ? null : price / (1 + vat) * rate - cost;
    const cell = tr.querySelector("[data-royalty]");
    cell.textContent = money(sym, roy);
    cell.className = roy == null ? "" : roy > 0 ? "pos" : "neg";
  });
}
$("prices-form").addEventListener("input", computePrices);
$("marketplace").addEventListener("change", () => {
  document.querySelectorAll("#prices-body tr").forEach((tr) => tr.classList.toggle("main", tr.dataset.mk === $("marketplace").value));
});
$("prices-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const prices = {};
  document.querySelectorAll("#prices-body tr").forEach((tr) => {
    const price = tr.querySelector("[data-price]").value, cost = tr.querySelector("[data-cost]").value;
    prices[tr.dataset.mk] = { price: price === "" ? null : Number(price), cost: cost === "" ? null : Number(cost) };
  });
  await savePublishing({ marketplace: $("marketplace").value, royalty_rate: Number($("rate").value), prices }, "prices-saved");
});

// --- Checklist KDP ------------------------------------------------------------------------
function renderChecklist() {
  const done = st.publishing.checklist || {};
  let total = 0, ok = 0;
  $("checklist").innerHTML = st.checklist.map((step) => `
    <div class="step"><h3>${esc(step.step)}</h3>
      ${step.items.map((it) => {
        total++; if (done[it.id]) ok++;
        const value = it.list ? (it.list.length ? `<div class="kw">${it.list.map((k) => `<span>${esc(k)}</span>`).join("")}</div>` : '<span class="muted">— genera la scheda prodotto —</span>')
          : it.html ? `<div class="desc" style="max-height:120px">${esc(it.value)}</div>` : esc(it.value);
        const copy = it.copy ? `<button type="button" class="btn sm" data-copy="${esc(it.value)}">Copia</button>`
          : it.list && it.list.length ? `<button type="button" class="btn sm" data-copy="${esc(it.list.join("\n"))}">Copia tutte</button>` : "";
        const dl = it.download ? `<a class="btn sm green" href="${it.download}">Scarica</a>` : "";
        return `<label class="ck ${done[it.id] ? "done" : ""}"><input type="checkbox" data-ck="${it.id}" ${done[it.id] ? "checked" : ""}>
          <span class="lbl">${esc(it.label)}</span><span class="val">${value}</span><span class="acts">${copy}${dl}</span></label>`;
      }).join("")}
    </div>`).join("");
  $("upload-progress").textContent = `${ok}/${total} fatte`;
  $("upload-bar").style.width = total ? `${(100 * ok) / total}%` : "0";
}
$("checklist").addEventListener("change", async (e) => {
  const ck = e.target.closest("[data-ck]");
  if (!ck) return;
  const checklist = { ...(st.publishing.checklist || {}), [ck.dataset.ck]: ck.checked };
  await savePublishing({ checklist });
});
$("checklist").addEventListener("click", (e) => {
  const c = e.target.closest("[data-copy]");
  if (c) { e.preventDefault(); copyText(c.dataset.copy, c); }
});

// --- Stato --------------------------------------------------------------------------------
function fillStatus() {
  const p = st.publishing;
  $("status").value = p.status; $("asin").value = p.asin; $("isbn").value = p.isbn;
  $("published_on").value = p.published_on; $("notes").value = p.notes;
  $("amazon-link").innerHTML = st.amazon_url ? `Pagina su Amazon: <a href="${st.amazon_url}" target="_blank" rel="noopener">${esc(st.amazon_url)}</a>` : "";
}
$("status-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await savePublishing({ status: $("status").value, asin: $("asin").value.trim(), isbn: $("isbn").value.trim(),
    published_on: $("published_on").value, notes: $("notes").value }, "status-saved");
});

async function savePublishing(changes, savedId) {
  const oldStatus = st.publishing.status;
  const body = { ...st.publishing, ...changes };
  try { await api(`/api/books/${BOOK}/publishing`, { method: "POST", body }); } catch (err) { return alert(err.message); }
  if (savedId) $(savedId).textContent = "Salvato ✓";
  await load();
  if (changes.status && changes.status !== oldStatus) location.reload(); // aggiorna l'etichetta di stato nell'intestazione
}

load().then(() => {
  const sub = (location.hash || "#listing").slice(1);
  showSub(["listing", "prices", "upload", "status"].includes(sub) ? sub : "listing");
});
// Clic su una sezione nel menu laterale
window.addEventListener("hashchange", () => {
  const sub = location.hash.slice(1);
  if (["listing", "prices", "upload", "status"].includes(sub)) showSub(sub);
});
