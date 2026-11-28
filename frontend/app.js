/* Vyúčtuj — frontend (vanilla JS, no build step).
 * Talks to the FastAPI backend in /backend. All business logic lives on the server;
 * this file only renders state and sends user actions. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const eur = (n) => (n == null ? "—" : new Intl.NumberFormat("sk-SK", { style: "currency", currency: "EUR" }).format(n));
const money = (n, cur) => (n == null ? "—" : `${Number(n).toLocaleString("sk-SK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${esc(cur || "")}`);
const fmtDT = (s) => (s ? s.replace("T", " ") : "—");
const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

const S = {
  config: null,
  trip: null,
  analysis: null,
  view: "home",
  seen: new Set(),
  queue: new Set(),
};
const STEPS = [
  ["trip", "Trip"],
  ["upload", "Upload"],
  ["review", "Review"],
  ["report", "Report"],
];
const TYPE_LABEL = {
  train_ticket: "Train ticket", bus_ticket: "Bus ticket", flight_ticket: "Flight", hotel_booking: "Hotel",
  taxi: "Taxi", public_transport: "City transport", meal: "Meal", parking: "Parking", fuel: "Fuel",
  note: "Note", other: "Other",
};
const TRANSPORT = new Set(["train_ticket", "bus_ticket", "flight_ticket"]);

const ICON = {
  upload: '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4"/><path d="M7 9l5-5 5 5"/><path d="M4 16v3a2 2 0 002 2h12a2 2 0 002-2v-3"/></svg>',
  pdf: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M14 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V9z"/><path d="M14 3v6h6"/><path d="M8 15h8M8 18h5"/></svg>',
  mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg>',
  note: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 3h10l4 4v14H5z"/><path d="M8 10h8M8 14h8M8 18h5"/></svg>',
  x: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  spark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
};

/* ------------------------------------------------------------------ API */
async function api(method, path, body) {
  const opts = { method, headers: {} };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error("Server is not reachable. Is the backend running?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`);
  return data;
}

function apply(data) {
  if (data.trip) S.trip = data.trip;
  if (data.analysis) S.analysis = data.analysis;
  try { localStorage.setItem("vyuctuj.trip", S.trip?.id || ""); } catch { /* storage unavailable */ }
}

const tripUrl = (p = "") => `/api/trips/${S.trip.id}${p}`;
const docs = () => Object.values(S.trip?.documents || {});
const fileUrl = (d) => tripUrl(`/documents/${d.id}/file`);

/* ------------------------------------------------------------------ toasts / modal */
function toast(msg, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `<span class="toast-dot" aria-hidden="true"></span><span>${esc(msg)}</span>`;
  $("#toasts").append(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, kind === "err" ? 6000 : 3500);
}

function modal(html, { wide = false } = {}) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog" aria-modal="true">${html}</div>`;
  const close = () => { bg.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => e.key === "Escape" && close();
  bg.addEventListener("click", (e) => { if (e.target === bg || e.target.closest("[data-close]")) close(); });
  document.addEventListener("keydown", onKey);
  document.body.append(bg);
  return { el: bg, close };
}

function preview(d) {
  let body;
  if (d.content_type.startsWith("image/")) body = `<img src="${fileUrl(d)}" alt="${esc(d.filename)}">`;
  else if (d.content_type === "application/pdf") body = `<iframe src="${fileUrl(d)}" title="${esc(d.filename)}"></iframe>`;
  else body = `<pre id="txt-preview">Loading…</pre>`;
  const m = modal(`<div class="row" style="margin-bottom:14px"><h3 style="margin:0">${esc(d.filename)}</h3><span class="spacer"></span>
    <button class="btn sm" data-close>Close</button></div>${body}`, { wide: true });
  if (!body.startsWith("<img") && !body.startsWith("<iframe")) {
    fetch(fileUrl(d)).then((r) => r.text()).then((t) => { $("#txt-preview", m.el).textContent = t; });
  }
}

/* ------------------------------------------------------------------ helpers */
function thumbHtml(d, cls = "thumb") {
  const scanning = d.status === "extracting" || S.queue.has(d.id);
  let inner;
  if (d.content_type.startsWith("image/")) inner = `<img src="${fileUrl(d)}" alt="" loading="lazy">`;
  else if (d.content_type === "application/pdf") inner = `<div class="fileicon">${ICON.pdf}PDF</div>`;
  else if (d.filename.endsWith(".eml")) inner = `<div class="fileicon">${ICON.mail}E-MAIL</div>`;
  else inner = `<div class="fileicon">${ICON.note}TEXT</div>`;
  return `<div class="${cls} ${scanning ? "scan" : ""}" data-preview="${d.id}">${inner}</div>`;
}

function statusChip(d) {
  const s = S.queue.has(d.id) && d.status !== "failed" ? "extracting" : d.status;
  if (s === "extracted" && d.source === "manual") return `<span class="status extracted">Entered manually</span>`;
  const label = {
    uploaded: "Uploaded", extracting: "AI reading…", extracted: "AI draft", verified: "Confirmed by you", failed: "Needs manual entry",
  }[s];
  return `<span class="status ${s}">${s === "extracting" ? '<span class="spinner"></span>' : ""}${label}</span>`;
}

function ring(conf) {
  const p = Math.round((conf ?? 0) * 100);
  const c = p >= 90 ? "var(--ok)" : p >= 75 ? "#a3e635" : p >= 50 ? "var(--warn)" : "var(--err)";
  return `<span class="ring" style="--p:${p};--c:${c}" title="AI confidence ${p}%"><span>${p}</span></span>`;
}

function enterCls(id) {
  return S.seen.has(id) ? "" : "enter";
}

function countUp(root) {
  $$("[data-count]", root).forEach((el) => {
    const target = parseFloat(el.dataset.count);
    const key = el.dataset.key;
    const from = countUp.prev[key] ?? 0;
    countUp.prev[key] = target;
    if (from === target) { el.textContent = eur(target); return; }
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / 900);
      const e = 1 - Math.pow(1 - k, 3);
      el.textContent = eur(from + (target - from) * e);
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });
}
countUp.prev = {};

/* ------------------------------------------------------------------ render */
function render() {
  const focusKey = document.activeElement?.dataset?.fkey;
  const app = $("#app");
  if (S.view === "home") app.innerHTML = viewHome();
  else app.innerHTML = stepper() + `<section class="view ${S.view !== render.last ? "anim" : ""}" data-view="${S.view}">${VIEWS[S.view]()}</section>`;
  render.last = S.view;
  bind();
  placeIndicator();
  countUp(app);
  for (const d of docs()) { S.seen.add(d.id); S.seen.add("r" + d.id); }
  for (const i of S.analysis?.issues || []) S.seen.add("i:" + i.id);
  if (focusKey) $(`[data-fkey="${CSS.escape(focusKey)}"]`)?.focus();
}

function go(view) {
  S.view = view;
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function stepper() {
  const order = STEPS.map((s) => s[0]);
  const cur = order.indexOf(S.view);
  const hasDocs = docs().length > 0;
  const allowed = { trip: true, upload: true, review: hasDocs, report: !!S.analysis?.ready };
  return `<nav class="stepper" aria-label="Progress"><div class="step-indicator"></div>${STEPS.map(([k, l], i) =>
    `<button class="step ${i === cur ? "active" : ""} ${i < cur ? "done" : ""}" data-go="${k}" ${allowed[k] ? "" : "disabled"}>
      <span class="n">${i < cur ? "✓" : i + 1}</span>${l}</button>`).join("")}</nav>`;
}

function placeIndicator() {
  const active = $(".step.active");
  const ind = $(".step-indicator");
  if (!active || !ind) return;
  ind.style.left = active.offsetLeft + "px";
  ind.style.width = active.offsetWidth + "px";
}

/* ---------- home ---------- */
function viewHome() {
  return `<section class="hero view anim">
    <p class="eyebrow">AI travel-expense assistant</p>
    <h1>Make the expense report <span class="grad">disappear.</span></h1>
    <p class="lead">Drop your receipts, tickets and hotel e-mails. AI reads them, the rules engine calculates
      allowances and currency, you confirm — and a ready-to-sign report comes out.</p>
    <div class="ctas">
      <button class="btn primary" id="demo-btn">${ICON.spark} Load demo trip (Lucia)</button>
      <button class="btn" id="start-btn">Start a new trip ${ICON.arrow}</button>
    </div>
    <div class="hero-stats">
      <div class="stat"><div class="num"><span class="before">~45 min</span><span class="to" aria-label="to">→</span><span class="after">5 min</span></div><div class="lbl">active time per trip</div><div class="tag">target · estimated</div></div>
      <div class="stat"><div class="num"><span class="before">~30</span><span class="to" aria-label="to">→</span><span class="after">0<span class="dash">–</span>3</span></div><div class="lbl">fields typed by hand</div><div class="tag">target · estimated</div></div>
      <div class="stat"><div class="num"><span class="before">2<span class="dash">–</span>3</span><span class="to" aria-label="to">→</span><span class="after">1</span></div><div class="lbl">hand-overs to accounting</div><div class="tag">target · estimated</div></div>
    </div>
  </section>`;
}

/* ---------- trip ---------- */
function viewTrip() {
  const i = S.trip.info;
  const f = (k, label, type = "text", ph = "") =>
    `<div class="field"><label for="t-${k}">${label}</label><input id="t-${k}" name="${k}" type="${type}" value="${esc(i[k])}" placeholder="${esc(ph)}"></div>`;
  return `<div class="panel">
    <h2>Trip details</h2>
    <p class="sub">Used to calculate the daily allowance and to check that documents match the trip.</p>
    <form id="trip-form" class="form-grid">
      ${f("employee", "Employee", "text", "Name Surname")}
      ${f("purpose", "Purpose", "text", "Client meeting …")}
      ${f("start", "Trip start", "datetime-local")}
      ${f("end", "Trip end", "datetime-local")}
      ${f("home_city", "Home city")}
      ${f("home_country", "Home country (ISO)", "text", "SK")}
      ${f("destinations", "Destinations", "text", "Wien (AT), Brno (CZ)")}
    </form>
    <div class="row" style="margin-top:22px"><span class="spacer"></span>
      <button class="btn primary" id="trip-save">Save & upload documents ${ICON.arrow}</button></div>
  </div>`;
}

/* ---------- upload ---------- */
function viewUpload() {
  const ds = docs();
  const done = ds.filter((d) => ["extracted", "verified", "failed"].includes(d.status) && !S.queue.has(d.id)).length;
  const pct = ds.length ? Math.round((done / ds.length) * 100) : 0;
  const busy = S.queue.size > 0;
  return `<label class="dropzone" id="dropzone">
      <input type="file" id="file-input" multiple accept="${esc((S.config?.allowed || []).join(","))}" hidden>
      <div class="icon">${ICON.upload}</div>
      <h3>Drop receipts, tickets & hotel e-mails here</h3>
      <p>or click to browse · up to ${S.config?.max_file_mb ?? 15} MB per file</p>
      <div class="types"><span class="chip">JPG / PNG photos</span><span class="chip">PDF tickets</span><span class="chip">.eml e-mails</span><span class="chip">.txt notes</span></div>
    </label>
    ${ds.length ? `<div class="progress" title="${pct}% read"><div style="width:${pct}%"></div></div>` : ""}
    <div class="doc-grid">${ds.map(docCard).join("")}</div>
    <div class="row" style="margin-top:24px">
      <button class="btn ghost" data-go="trip">← Trip details</button><span class="spacer"></span>
      ${ds.some((d) => d.status === "uploaded" || d.status === "failed") && !busy ? `<button class="btn" id="extract-all">${ICON.spark} Read with AI</button>` : ""}
      <button class="btn primary" data-go="review" ${ds.length && !busy ? "" : "disabled"}>
        ${busy ? `AI is reading ${S.queue.size} document(s)…` : `Review ${ds.length} document(s)`} ${ICON.arrow}</button>
    </div>`;
}

function docCard(d) {
  const f = d.extraction?.fields;
  const meta = f
    ? `<span>${esc(TYPE_LABEL[f.doc_type] || f.doc_type)}</span>${f.amount != null ? `<span class="amount">${money(f.amount, f.currency)}</span>` : ""}`
    : `<span>${kb(d.size)}</span>`;
  return `<article class="doc-card ${enterCls(d.id)}">
    <button class="x-btn" data-del="${d.id}" title="Remove">${ICON.x}</button>
    ${thumbHtml(d)}
    <div class="doc-body">
      <div class="doc-name" title="${esc(d.filename)}">${esc(d.filename)}</div>
      <div class="doc-meta">${statusChip(d)}${d.extraction ? ring(d.extraction.confidence) : ""}</div>
      <div class="doc-meta">${meta}</div>
    </div>
  </article>`;
}

/* ---------- review ---------- */
const FIELDS_COMMON = [["doc_type", "Type", "select"], ["vendor", "Vendor"], ["date", "Date", "date"], ["amount", "Amount", "number"], ["currency", "Currency"]];
const FIELDS_BY = {
  transport: [["departure_datetime", "Departure", "datetime-local"], ["arrival_datetime", "Arrival", "datetime-local"],
    ["from_city", "From city"], ["from_country", "From country"], ["to_city", "To city"], ["to_country", "To country"],
    ["has_receipt", "This document is the receipt / invoice", "checkbox"]],
  hotel_booking: [["check_in", "Check-in", "date"], ["check_out", "Check-out", "date"], ["nights", "Nights", "number"],
    ["city", "City"], ["country", "Country"], ["breakfast_included", "Breakfast included in price", "checkbox"],
    ["has_receipt", "This document is the receipt / invoice", "checkbox"]],
  other: [["city", "City"], ["country", "Country"], ["has_receipt", "This document is the receipt / invoice", "checkbox"]],
};
const REQUIRED = ["date", "amount", "currency"];

function fieldHtml(d, [k, label, type = "text"]) {
  const f = d.extraction?.fields || {};
  const unsure = d.extraction?.uncertain_fields?.includes(k) && !d.edited_fields.includes(k);
  const edited = d.edited_fields.includes(k);
  const missing = REQUIRED.includes(k) && (f[k] == null || f[k] === "") && f.doc_type !== "note";
  const badge = edited ? '<span class="badge edited">edited by you</span>'
    : unsure ? '<span class="badge unsure">AI unsure</span>'
    : missing ? '<span class="badge missing">required</span>' : "";
  const key = `${d.id}:${k}`;
  if (type === "checkbox") {
    return `<label class="check field ${unsure ? "unsure" : ""}"><input type="checkbox" data-doc="${d.id}" data-k="${k}" data-fkey="${key}" ${f[k] ? "checked" : ""}> ${label} ${badge}</label>`;
  }
  let input;
  if (type === "select") {
    input = `<select data-doc="${d.id}" data-k="${k}" data-fkey="${key}">${Object.entries(TYPE_LABEL).map(([v, l]) =>
      `<option value="${v}" ${f[k] === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  } else {
    input = `<input type="${type}" ${type === "number" ? 'step="0.01"' : ""} data-doc="${d.id}" data-k="${k}" data-fkey="${key}" value="${esc(f[k] ?? "")}">`;
  }
  return `<div class="field ${unsure ? "unsure" : ""} ${missing ? "missing" : ""} ${edited ? "edited" : ""}"><label>${label} ${badge}</label>${input}</div>`;
}

function reviewDoc(d) {
  const f = d.extraction?.fields;
  const failed = d.status === "failed" || !f;
  const type = f?.doc_type || "other";
  const group = TRANSPORT.has(type) ? "transport" : type === "hotel_booking" ? "hotel_booking" : "other";
  const fields = [...FIELDS_COMMON, ...FIELDS_BY[group]];
  const notes = d.extraction?.notes?.length ? `<div class="notes">${d.extraction.notes.map(esc).join("<br>")}</div>` : "";
  const err = failed ? `<div class="notes err"><b>AI could not read this document.</b> ${esc(d.error || "")}<br>Fill the fields below manually — nothing else is blocked.</div>` : "";
  const meal = type === "meal" ? `<div class="notes info">Meals are normally covered by the daily allowance.
      <div class="row" style="margin-top:8px"><div class="seg">
        <button data-reimb="${d.id}" data-v="false" class="${d.reimbursable === false ? "on" : ""}">Keep excluded</button>
        <button data-reimb="${d.id}" data-v="true" class="${d.reimbursable === true ? "on" : ""}">Client hospitality — claim it</button>
      </div></div></div>` : "";
  const src = d.source === "mock" ? "AI draft · MOCK provider (simulated)" : d.source === "perun" ? "AI draft · PERUN" : d.source === "claude" ? "AI draft · Claude" : d.source === "manual" ? "Entered manually" : "";
  const emptyFailed = failed && !f ? { ...d, extraction: { fields: { doc_type: "other" }, uncertain_fields: [], notes: [] } } : d;
  return `<article class="rdoc ${enterCls("r" + d.id)} ${d.status === "verified" ? "verified" : ""}" id="doc-${d.id}">
    <div class="rdoc-head">
      <div class="mini" data-preview="${d.id}">${d.content_type.startsWith("image/") ? `<img src="${fileUrl(d)}" alt="">` : d.content_type === "application/pdf" ? ICON.pdf : ICON.mail}</div>
      <div class="rdoc-title"><b title="${esc(d.filename)}">${esc(d.filename)}</b>
        <small>${f ? esc(TYPE_LABEL[type]) + (f.vendor ? " · " + esc(f.vendor) : "") : "Not read"}</small></div>
      ${d.extraction ? ring(d.extraction.confidence) : ""}${statusChip(d)}
    </div>
    <div class="rdoc-body">
      ${err}${notes}${meal}
      <div class="form-grid">${fields.map((x) => fieldHtml(emptyFailed, x)).join("")}</div>
      <div class="field" style="margin-top:12px"><label>Description</label>
        <input data-doc="${d.id}" data-k="description" data-fkey="${d.id}:description" value="${esc(f?.description ?? "")}"></div>
    </div>
    <div class="rdoc-foot">
      <span class="provenance">${src}${d.edited_fields.length ? ` · ${d.edited_fields.length} field(s) corrected by you` : ""}</span>
      <span class="spacer"></span>
      ${failed && d.status === "failed" ? `<button class="btn sm" data-retry="${d.id}">Retry AI</button>` : ""}
      <button class="btn sm ghost danger" data-del="${d.id}">Remove</button>
      ${d.status === "verified"
        ? `<button class="btn sm" data-verify="${d.id}" data-v="false">Undo confirm</button>`
        : `<button class="btn sm ok" data-verify="${d.id}" data-v="true" ${f ? "" : "disabled"}>✓ Confirm</button>`}
    </div>
  </article>`;
}

function issueHtml(i) {
  const act = {
    edit: `<button class="btn sm" data-jump="${i.doc_id}">Show document</button>`,
    decide: `<button class="btn sm" data-jump="${i.doc_id}">Decide</button>`,
    explain: `<button class="btn sm" data-explain="${esc(i.id)}">${i.resolved ? "View statement" : "Draft statement with AI"}</button>
              <button class="btn sm ghost" data-go="upload">Upload receipt</button>`,
    upload: `<button class="btn sm" data-go="upload">Upload document</button>`,
    trip: `<button class="btn sm" data-go="trip">Edit trip</button>`,
  }[i.action] || "";
  return `<div class="issue ${i.severity} ${i.resolved ? "resolved" : ""} ${enterCls("i:" + i.id)}">
    <div class="ic">${i.resolved ? "✓" : i.severity === "error" ? "!" : "?"}</div>
    <div><b>${esc(i.title)}</b><p>${esc(i.detail)}</p>${i.resolved ? "" : act}</div></div>`;
}

function timelineHtml(a) {
  if (!a.timeline.length) return '<p class="sub">Appears once documents are read.</p>';
  return `<div class="timeline">${a.timeline.map((t, n) => {
    const cls = TRANSPORT.has(t.doc_type) ? "transport" : t.doc_type === "hotel_booking" ? "hotel" : !t.has_receipt ? "missing" : "";
    return `<div class="tl ${cls}" style="animation-delay:${n * 60}ms"><time>${fmtDT(t.at)}${t.end ? " → " + fmtDT(t.end).slice(-5) : ""}</time>
      <div>${esc(TYPE_LABEL[t.doc_type] || t.doc_type)} · ${esc(t.title)}</div><small>${esc(t.place || "")}${t.has_receipt ? "" : " · no receipt"}</small></div>`;
  }).join("")}</div>`;
}

function totalsHtml(a) {
  return `<div class="totals">
    <div class="trow"><span>Expenses</span><b data-count="${a.totals.expenses_eur}" data-key="exp"></b></div>
    <div class="trow"><span>Daily allowances</span><b data-count="${a.totals.allowances_eur}" data-key="allow"></b></div>
    ${a.totals.on_hold_eur ? `<div class="trow faint"><span>On hold (no receipt)</span><b>${eur(a.totals.on_hold_eur)}</b></div>` : ""}
    ${a.totals.excluded_eur ? `<div class="trow faint"><span>Excluded (meals)</span><b>${eur(a.totals.excluded_eur)}</b></div>` : ""}
    <div class="trow big"><span>To reimburse</span><b data-count="${a.totals.total_eur}" data-key="total"></b></div>
  </div>`;
}

function viewReview() {
  const a = S.analysis;
  const ds = docs();
  const open = a.issues.filter((i) => !i.resolved);
  const errors = open.filter((i) => i.severity === "error").length;
  const confirmable = ds.filter((d) => d.status === "extracted" && d.extraction?.confidence >= 0.9 && !d.extraction.uncertain_fields.length && d.extraction.fields.doc_type !== "meal");
  const blocking = [];
  if (a.blocking.errors) blocking.push(`${a.blocking.errors} blocking issue(s)`);
  if (a.blocking.unverified_documents) blocking.push(`${a.blocking.unverified_documents} document(s) to confirm`);
  return `<div class="review">
    <div>
      <div class="panel" style="margin-bottom:16px">
        <div class="row"><div><h2>Review the AI draft</h2>
          <p class="sub" style="margin:0">Yellow = AI unsure · red = missing · nothing is final until you confirm each document.</p></div>
          <span class="spacer"></span>
          ${confirmable.length ? `<button class="btn sm" id="confirm-high">✓ Confirm ${confirmable.length} high-confidence</button>` : ""}
        </div>
      </div>
      ${ds.map(reviewDoc).join("")}
      ${ds.length ? "" : '<div class="panel">No documents yet. <button class="btn sm" data-go="upload">Upload</button></div>'}
    </div>
    <aside class="side">
      <div class="panel">
        <h3>Checks <span class="count ${errors ? "err" : open.length ? "" : "ok"}">${open.length ? `${open.length} open` : "all clear"}</span></h3>
        ${a.issues.length ? a.issues.map(issueHtml).join("") : '<p class="sub">No problems found.</p>'}
      </div>
      <div class="panel"><h3>Totals <small class="provenance">calculated by rules, not AI</small></h3>${totalsHtml(a)}
        <button class="btn primary" id="to-report" style="width:100%;margin-top:16px" ${a.ready ? "" : "disabled"}>
          ${a.ready ? `Generate report ${ICON.arrow}` : esc("Still needed: " + blocking.join(", "))}</button>
      </div>
      <div class="panel"><h3>Reconstructed trip</h3>${timelineHtml(a)}</div>
    </aside>
  </div>`;
}

/* ---------- report ---------- */
function viewReport() {
  const a = S.analysis;
  const t = S.trip;
  const i = t.info;
  const tag = { ok: '<span class="tag ok">receipt</span>', statement: '<span class="tag st">statement</span>',
    excluded: '<span class="tag ex">excluded</span>', on_hold: '<span class="tag hold">on hold</span>' };
  const sources = [...new Set(a.expenses.map((e) => e.source).filter((s) => s && s !== "EUR"))];
  const statements = Object.entries(t.explanations);
  const m = a.metrics;
  const mins = m.elapsed_seconds != null ? Math.max(1, Math.round(m.elapsed_seconds / 60)) : null;
  const submitted = t.submitted;
  return `<div class="report-layout">
    <div class="paper-col">
      <div class="paper">
        <div class="stamp ${submitted ? "sub" : ""}">${submitted ? "SUBMITTED (SIMULATED)" : "DRAFT · REVIEWED BY EMPLOYEE"}</div>
        <h2>Vyúčtovanie pracovnej cesty</h2>
        <div style="color:#6b7280;font-size:13px">Business trip expense report · prototype output</div>
        <div class="meta">
          <div><span>Employee</span>${esc(i.employee)}</div><div><span>Purpose</span>${esc(i.purpose)}</div>
          <div><span>Trip</span>${fmtDT(i.start)} – ${fmtDT(i.end)}</div><div><span>Route</span>${esc(i.home_city)} → ${esc(i.destinations)}</div>
        </div>
        <h4>Expenses</h4>
        <div class="table-scroll"><table><thead><tr><th>Date</th><th>Category</th><th>Vendor / description</th><th class="num">Original</th><th class="num">Rate</th><th class="num">EUR</th><th></th></tr></thead>
        <tbody>${a.expenses.map((e) => `<tr><td>${e.date}</td><td>${esc(e.category)}</td><td>${esc(e.vendor || "")}<br><small style="color:#6b7280">${esc(e.description || "")}</small></td>
          <td class="num">${money(e.amount, e.currency)}</td><td class="num">${e.currency === "EUR" ? "—" : e.rate ?? "?"}</td>
          <td class="num">${eur(e.eur)}</td><td>${tag[e.status]}</td></tr>`).join("")}</tbody></table></div>
        <h4>Daily allowances (stravné)</h4>
        <div class="table-scroll"><table><thead><tr><th>Date</th><th>Country</th><th class="num">Hours</th><th class="num">Base</th><th>Reductions</th><th class="num">EUR</th></tr></thead>
        <tbody>${a.allowances.map((l) => `<tr><td>${l.date}</td><td>${l.country}</td><td class="num">${l.hours.toFixed(1)}</td>
          <td class="num">${money(l.base, l.currency)}${l.pct ? ` <small>(${l.pct * 100}%)</small>` : ""}</td>
          <td>${l.reductions.map((r) => `${esc(r.reason)} −${money(r.amount, l.currency)}`).join("<br>") || "—"}</td><td class="num">${eur(l.eur)}</td></tr>`).join("")}</tbody></table></div>
        ${statements.length ? `<h4>Statements in lieu of receipt</h4>${statements.map(([, txt]) => `<pre>${esc(txt)}</pre>`).join("")}` : ""}
        <div class="grand"><span>Total to reimburse</span><span>${eur(a.totals.total_eur)}</span></div>
        <div class="foot">
          Exchange rates: ${esc(sources.join("; ") || "all EUR")}. Allowance rates: ${esc(a.rates_status)}.<br>
          Data extracted by AI, calculated by deterministic rules, every document confirmed by the employee. ${m.documents} supporting documents attached.
          ${submitted ? `<br>Submission reference ${esc(submitted.reference)} — ${esc(submitted.target)}.` : ""}
        </div>
      </div>
    </div>
    <aside class="side no-print">
      <div class="panel">
        ${submitted ? `<div class="success"><svg class="check-anim" viewBox="0 0 52 52"><circle cx="26" cy="26" r="25" fill="none" stroke="#34d399" stroke-width="2"/><path fill="none" stroke="#34d399" stroke-width="4" stroke-linecap="round" d="M14 27l8 8 16-16"/></svg>
          <h3 style="justify-content:center">Sent to accounting — simulated</h3><p class="sub">Reference ${esc(submitted.reference)}. No data left this computer.</p></div>`
          : `<h3>Ready to send</h3><p class="sub">Check the report, then hand it over. The accounting integration is <b>simulated</b> in this prototype.</p>`}
        <div class="row">
          <button class="btn" id="print-btn">Save as PDF / Print</button>
          ${submitted ? "" : `<button class="btn primary" id="submit-btn">Submit (simulated) ${ICON.arrow}</button>`}
        </div>
        <div class="row" style="margin-top:10px"><button class="btn sm ghost" data-go="review">← Back to review</button></div>
      </div>
      <div class="panel receipt-card">
        <h3>Hassle receipt</h3>
        <table><thead><tr><th></th><th>Before</th><th>With Expensify</th></tr></thead><tbody>
          <tr><td>Active time</td><td>~45 min <span class="label estimated">est.</span></td><td class="after">${mins != null ? `${mins} min` : "—"} <span class="label measured">measured</span></td></tr>
          <tr><td>Manual steps</td><td>7 <span class="label estimated">est.</span></td><td class="after">3 <span class="label measured">counted</span></td></tr>
          <tr><td>Fields typed by hand</td><td>~${m.auto_filled_fields + m.human_edits} <span class="label estimated">est.</span></td><td class="after">${m.human_edits} <span class="label measured">measured</span></td></tr>
          <tr><td>Fields filled by AI</td><td>0</td><td class="after">${m.auto_filled_fields} <span class="label measured">measured</span></td></tr>
          <tr><td>Problems found before sending</td><td>usually by accounting <span class="label estimated">est.</span></td><td class="after">${m.issues_found} <span class="label measured">measured</span></td></tr>
          <tr><td>Hand-overs to accounting</td><td><span class="range">2<span class="dash">–</span>3</span> <span class="label estimated">est.</span></td><td class="after">1 <span class="label simulated">simulated</span></td></tr>
        </tbody></table>
        <p class="provenance" style="margin-top:10px">“Before” figures are estimates from the manual walkthrough in SCENARIO.md; replace them with timed runs.</p>
      </div>
    </aside>
  </div>`;
}

const VIEWS = { trip: viewTrip, upload: viewUpload, review: viewReview, report: viewReport };

/* ------------------------------------------------------------------ actions */
async function ensureTrip() {
  if (!S.trip) apply(await api("POST", "/api/trips"));
}

async function startTrip() {
  S.trip = null; S.seen.clear(); S.queue.clear(); countUp.prev = {};
  await ensureTrip();
  go("trip");
}

async function loadDemo() {
  S.trip = null; S.seen.clear(); S.queue.clear(); countUp.prev = {};
  await ensureTrip();
  const res = await api("POST", tripUrl("/demo"));
  apply(res);
  go("upload");
  toast("Demo trip loaded — 7 synthetic documents. AI is reading them…");
  extractMany(res.added);
}

async function uploadFiles(fileList) {
  if (!fileList.length) return;
  await ensureTrip();
  const fd = new FormData();
  [...fileList].forEach((f) => fd.append("files", f));
  const res = await api("POST", tripUrl("/documents"), fd);
  apply(res);
  res.errors.forEach((e) => toast(e, "err"));
  render();
  extractMany(res.added);
}

async function extractMany(ids) {
  ids.forEach((id) => S.queue.add(id));
  render();
  const list = [...ids];
  const worker = async () => {
    while (list.length) {
      const id = list.shift();
      try {
        apply(await api("POST", tripUrl(`/documents/${id}/extract`)));
      } catch (e) {
        toast(e.message, "err");
      }
      S.queue.delete(id);
      if (S.view === "upload" || S.view === "review") render();
    }
  };
  await Promise.all([worker(), worker(), worker()]);
  const failed = ids.filter((id) => S.trip.documents[id]?.status === "failed").length;
  if (failed) toast(`${failed} document(s) could not be read by AI — enter them manually in Review.`, "err");
  else if (ids.length) toast("All documents read. Review the AI draft.", "ok");
}

async function patchDoc(id, body) {
  try {
    apply(await api("PATCH", tripUrl(`/documents/${id}`), body));
  } catch (e) {
    toast(e.message, "err");
  }
  render();
}

function readInput(el) {
  if (el.type === "checkbox") return el.checked;
  if (el.type === "number") return el.value === "" ? null : el.dataset.k === "nights" ? parseInt(el.value, 10) : parseFloat(el.value);
  const v = el.value.trim();
  return ["currency", "country", "from_country", "to_country"].includes(el.dataset.k) ? v.toUpperCase() : v;
}

function jumpTo(docId) {
  if (S.view !== "review") go("review");
  requestAnimationFrame(() => {
    const el = $(`#doc-${docId}`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1600);
  });
}

async function explain(issueId) {
  const issue = S.analysis.issues.find((i) => i.id === issueId);
  const existing = S.trip.explanations[issueId] || "";
  const m = modal(`<h3>Statement in lieu of receipt</h3>
    <p class="sub">${esc(issue.title)} — ${esc(issue.detail)}</p>
    <div class="field"><label>Statement (čestné vyhlásenie)</label><textarea id="ex-text" placeholder="Click “Draft with AI” or write it yourself…">${esc(existing)}</textarea></div>
    <div class="notes info" style="margin-top:12px">AI only drafts. The statement is added to the report only after you edit and accept it.</div>
    <div class="row" style="margin-top:6px"><button class="btn" id="ex-draft">${ICON.spark} Draft with AI</button><span class="spacer"></span>
      <button class="btn ghost" data-close>Cancel</button><button class="btn primary" id="ex-accept">Accept statement</button></div>`);
  $("#ex-draft", m.el).onclick = async (ev) => {
    const b = ev.currentTarget;
    b.disabled = true; b.innerHTML = '<span class="spinner"></span> Drafting…';
    try {
      const r = await api("POST", tripUrl(`/issues/${encodeURIComponent(issueId)}/draft`));
      $("#ex-text", m.el).value = r.draft;
    } catch (e) { toast(e.message, "err"); }
    b.disabled = false; b.innerHTML = `${ICON.spark} Draft again`;
  };
  $("#ex-accept", m.el).onclick = async () => {
    try {
      apply(await api("PUT", tripUrl(`/issues/${encodeURIComponent(issueId)}/explanation`), { text: $("#ex-text", m.el).value }));
      m.close(); render(); toast("Statement accepted and attached to the report.", "ok");
    } catch (e) { toast(e.message, "err"); }
  };
}

/* ------------------------------------------------------------------ events */
function bind() {
  const on = (sel, ev, fn) => $$(sel).forEach((el) => el.addEventListener(ev, fn));
  const safe = (fn) => async (e) => { try { await fn(e); } catch (err) { toast(err.message, "err"); } };

  $("#demo-btn")?.addEventListener("click", safe(loadDemo));
  $("#start-btn")?.addEventListener("click", safe(startTrip));
  on("[data-go]", "click", (e) => { const v = e.currentTarget.dataset.go; if (!e.currentTarget.disabled) go(v); });
  on("[data-preview]", "click", (e) => preview(S.trip.documents[e.currentTarget.dataset.preview]));

  $("#trip-save")?.addEventListener("click", safe(async () => {
    const info = Object.fromEntries(new FormData($("#trip-form")).entries());
    info.home_country = (info.home_country || "SK").toUpperCase();
    apply(await api("PUT", tripUrl(), info));
    go(docs().length ? "review" : "upload");
  }));

  const dz = $("#dropzone");
  if (dz) {
    const input = $("#file-input");
    input.addEventListener("change", safe(() => uploadFiles(input.files)));
    ["dragenter", "dragover"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.add("over"); }));
    ["dragleave", "drop"].forEach((t) => dz.addEventListener(t, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
    dz.addEventListener("drop", safe((e) => uploadFiles(e.dataTransfer.files)));
  }
  $("#extract-all")?.addEventListener("click", () =>
    extractMany(docs().filter((d) => d.status === "uploaded" || d.status === "failed").map((d) => d.id)));

  on("[data-del]", "click", safe(async (e) => {
    e.stopPropagation();
    const id = e.currentTarget.dataset.del;
    const btn = e.currentTarget;
    if (!btn.dataset.armed) { // two-step delete instead of confirm()
      btn.dataset.armed = "1"; btn.classList.add("danger");
      if (btn.classList.contains("x-btn")) btn.style.opacity = 1, btn.style.color = "var(--err)";
      else btn.textContent = "Click again to remove";
      setTimeout(() => { delete btn.dataset.armed; }, 3000);
      return;
    }
    apply(await api("DELETE", tripUrl(`/documents/${id}`)));
    render();
  }));

  on("[data-doc][data-k]", "change", (e) => {
    const el = e.currentTarget;
    patchDoc(el.dataset.doc, { fields: { [el.dataset.k]: readInput(el) } });
  });
  on("[data-verify]", "click", (e) => patchDoc(e.currentTarget.dataset.verify, { verified: e.currentTarget.dataset.v === "true" }));
  on("[data-reimb]", "click", (e) => patchDoc(e.currentTarget.dataset.reimb, { reimbursable: e.currentTarget.dataset.v === "true" }));
  on("[data-retry]", "click", (e) => extractMany([e.currentTarget.dataset.retry]));
  on("[data-jump]", "click", (e) => jumpTo(e.currentTarget.dataset.jump));
  on("[data-explain]", "click", (e) => explain(e.currentTarget.dataset.explain));

  $("#confirm-high")?.addEventListener("click", safe(async () => {
    const ids = docs().filter((d) => d.status === "extracted" && d.extraction?.confidence >= 0.9 && !d.extraction.uncertain_fields.length && d.extraction.fields.doc_type !== "meal").map((d) => d.id);
    for (const id of ids) apply(await api("PATCH", tripUrl(`/documents/${id}`), { verified: true }));
    render();
    toast(`${ids.length} high-confidence document(s) confirmed. Check the rest one by one.`, "ok");
  }));
  $("#to-report")?.addEventListener("click", safe(async () => { apply(await api("POST", tripUrl("/report"))); go("report"); }));
  $("#print-btn")?.addEventListener("click", () => window.print());
  $("#submit-btn")?.addEventListener("click", safe(async () => { apply(await api("POST", tripUrl("/submit"))); render(); toast("Submitted — simulated, nothing was sent.", "ok"); }));
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  try {
    S.config = await api("GET", "/api/config");
    const pill = $("#provider-pill");
    pill.className = `pill ${S.config.is_mock ? "mock" : "live"}`;
    pill.lastElementChild.textContent = S.config.is_mock ? "AI: MOCK — simulated" : `AI: ${S.config.provider}`;
    pill.title = S.config.is_mock
      ? "No API key configured. Extraction is simulated for the synthetic demo documents only."
      : "Real AI extraction is enabled.";
  } catch (e) {
    toast(e.message, "err");
  }
  let saved = "";
  try { saved = localStorage.getItem("vyuctuj.trip") || ""; } catch { /* ignore */ }
  if (saved) {
    try {
      apply(await api("GET", `/api/trips/${saved}`));
      S.view = S.trip.submitted || S.trip.report_at ? "report" : docs().length ? "review" : "trip";
      if (S.view === "report" && !S.analysis.ready) S.view = "review";
    } catch { S.trip = null; }
  }
  $("#home-link").addEventListener("click", (e) => { e.preventDefault(); go("home"); });
  $("#new-trip-btn").addEventListener("click", () => { S.trip = null; try { localStorage.removeItem("vyuctuj.trip"); } catch { /* ignore */ } go("home"); });
  window.addEventListener("resize", placeIndicator);
  render();
}

boot();
