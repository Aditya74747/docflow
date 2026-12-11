/* Docflow UI — no build step, no framework. */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const app = $("#app");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const h = (strings, ...vals) => strings.reduce((a, s, i) => a + s + (i < vals.length ? vals[i] : ""), "");

async function api(path, opts = {}, retried = false) {
  const r = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}, ...opts,
    body: opts.body && !(opts.body instanceof FormData) ? JSON.stringify(opts.body) : opts.body });
  if (r.status === 401 && !retried) {
    // DOCFLOW_API_KEY is set on the server: ask once, keep it in a cookie so images and downloads work too
    const key = prompt("This Docflow instance needs an API key:");
    if (key) { document.cookie = `docflow_key=${encodeURIComponent(key)}; path=/; SameSite=Strict`; return api(path, opts, true); }
  }
  if (!r.ok) throw new Error((await r.text()).slice(0, 300));
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
function toast(msg, ms = 2600) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms);
}
const money = (v, cur) => v == null ? "—" : (cur ? cur + " " : "") + Number(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (v, d = 1) => v == null ? "—" : (v * 100).toFixed(d) + "%";
const usd = (v) => v == null ? "—" : v < 0.01 && v > 0 ? "$" + v.toFixed(5) : "$" + v.toFixed(v < 10 ? 3 : 2);
const ago = (iso) => { if (!iso) return ""; const s = (Date.now() - new Date(iso)) / 1000;
  return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : new Date(iso).toLocaleDateString(); };
const pretty = (k) => k.replace(/_/g, " ").replace(/\bvat\b/i, "VAT").replace(/\biban\b/i, "IBAN").replace(/\bpo\b/i, "PO").replace(/^./, (c) => c.toUpperCase());

const STATUS = {
  queued: ["b-mute", "Queued"], processing: ["b-info spin", "Processing"], auto_approved: ["b-good", "Auto-approved"],
  needs_review: ["b-warn", "Needs review"], approved: ["b-good", "Approved"], rejected: ["b-mute", "Rejected"], failed: ["b-crit", "Failed"],
};
const badge = (s, audit) => { const [c, l] = STATUS[s] || ["b-mute", s]; return `<span class="badge ${c}">${l}</span>` + (audit ? ` <span class="badge b-info">QA audit</span>` : ""); };

let SCHEMAS = null, CONFIG = null;
async function schemas() { return SCHEMAS || (SCHEMAS = await api("/api/schemas")); }

let pollTimer = null;
function stopPoll() { clearTimeout(pollTimer); pollTimer = null; }

async function refreshCounts() {
  try {
    const r = await api("/api/documents?status=needs_review&limit=1");
    const c = $("#review-count"); c.hidden = !r.total; c.textContent = r.total;
    CONFIG = CONFIG || await api("/api/config");
    $("#top-meta").innerHTML = `<span>Provider: <b>${esc(CONFIG.provider)}</b>${CONFIG.provider === "openai" ? " · " + esc(CONFIG.tiers.map(t => t.model).join(" → ")) : ""}</span>`;
  } catch (e) { /* ignore */ }
}

// ------------------------------------------------------------------ router
const routes = { inbox: viewInbox, review: viewReview, payments: viewPayments, dashboard: viewDashboard, pos: viewPOs, audit: viewAudit, settings: viewSettings };
async function route() {
  stopPoll(); document.onkeydown = null; window.onresize = null;
  const [name, arg] = (location.hash.replace(/^#\/?/, "") || "inbox").split("/");
  $$("nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === name));
  try { await (routes[name] || viewInbox)(arg); } catch (e) { app.innerHTML = `<div class="card empty">Error: ${esc(e.message)}</div>`; }
  refreshCounts();
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ inbox
let inboxFilter = "";
async function viewInbox() {
  app.innerHTML = h`
    <div class="row" style="margin-bottom:14px"><div><h1>Inbox</h1><p class="sub" style="margin:0">Upload invoices, receipts, purchase orders or delivery notes — PDF, scans or phone photos.</p></div>
      <div class="spacer"></div><button id="seed">Load sample documents</button></div>
    <label class="drop" id="drop"><input type="file" id="file" multiple accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.webp,.heic" hidden>
      <strong>Drop files here or click to upload</strong><span class="muted">Each file is classified, extracted, validated and routed automatically</span></label>
    <div class="card" style="margin-top:16px;padding:12px 14px">
      <div class="row" style="margin-bottom:8px"><div class="chips" id="chips"></div><div class="spacer"></div>
        <input id="q" placeholder="Search filename" style="max-width:220px"></div>
      <div id="list"></div></div>`;
  const filters = [["", "All"], ["needs_review", "Needs review"], ["auto_approved", "Auto-approved"], ["approved", "Approved"], ["queued,processing", "In progress"], ["failed", "Failed"], ["rejected", "Rejected"]];
  $("#chips").innerHTML = filters.map(([v, l]) => `<span class="chip ${v === inboxFilter ? "on" : ""}" data-v="${v}">${l}</span>`).join("");
  $("#chips").onclick = (e) => { const c = e.target.closest(".chip"); if (!c) return; inboxFilter = c.dataset.v; viewInbox(); };
  const drop = $("#drop"), file = $("#file");
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => upload(e.dataTransfer.files));
  file.onchange = () => upload(file.files);
  $("#seed").onclick = async () => { $("#seed").disabled = true; await api("/api/demo/seed?n=8", { method: "POST" }); toast("Generating 8 sample invoices…"); setTimeout(loadList, 1500); };
  let qt; $("#q").oninput = () => { clearTimeout(qt); qt = setTimeout(loadList, 250); };
  await loadList();
}
async function upload(files) {
  if (!files.length) return;
  const fd = new FormData(); [...files].forEach((f) => fd.append("files", f));
  toast(`Uploading ${files.length} file(s)…`);
  const res = await api("/api/documents", { method: "POST", body: fd });
  const bad = res.filter((r) => r.status === "error"), dup = res.filter((r) => r.status === "duplicate");
  toast(`${res.length - bad.length - dup.length} queued` + (dup.length ? ` · ${dup.length} duplicate(s) skipped` : "") + (bad.length ? ` · ${bad.length} failed: ${bad[0].error}` : ""), 4000);
  loadList();
}
async function loadList() {
  if (!$("#list")) return;
  const q = $("#q")?.value || "";
  const r = await api(`/api/documents?limit=200${inboxFilter ? "&status=" + inboxFilter : ""}${q ? "&q=" + encodeURIComponent(q) : ""}`);
  $("#list").innerHTML = !r.items.length ? `<div class="empty">No documents yet. Upload a file or load the samples.</div>` : h`
    <table><thead><tr><th>#</th><th>File</th><th>Status</th><th>Type</th><th>Vendor</th><th>Number</th><th class="num">Total</th><th>Why</th><th class="num">Cost</th><th>Received</th></tr></thead>
    <tbody>${r.items.map((d) => h`<tr class="click" data-id="${d.id}">
      <td class="muted">${d.id}</td><td class="truncate" style="max-width:220px">${esc(d.filename)}</td><td>${badge(d.status, d.audit)}</td>
      <td>${esc(d.doc_type ? pretty(d.doc_type) : "")}</td><td class="truncate" style="max-width:200px">${esc(d.vendor || "")}</td><td class="mono">${esc(d.number || "")}</td>
      <td class="num">${d.total != null ? money(d.total, d.currency) : ""}</td>
      <td class="truncate muted" style="max-width:260px" title="${esc(d.routing_reason || "")}">${esc(shortReason(d))}</td>
      <td class="num muted">${d.status === "queued" || d.status === "processing" ? "" : usd(d.cost_usd)}</td><td class="muted">${ago(d.created_at)}</td></tr>`).join("")}</tbody></table>`;
  $$("#list tr[data-id]").forEach((tr) => (tr.onclick = () => (location.hash = "#/review/" + tr.dataset.id)));
  if (r.items.some((d) => d.status === "queued" || d.status === "processing")) { stopPoll(); pollTimer = setTimeout(() => { loadList(); refreshCounts(); }, 2000); }
}
function shortReason(d) {
  if (!d.routing_reason) return "";
  if (d.status === "auto_approved") return "All checks passed";
  const parts = d.routing_reason.split("; ");
  return parts[0] + (parts.length > 1 ? ` (+${parts.length - 1} more)` : "");
}

// ------------------------------------------------------------------ review
const R = {};  // review state
async function viewReview(id) {
  if (!id) {
    const n = await api("/api/review/next");
    if (n.id) { location.replace("#/review/" + n.id); return; }
    app.innerHTML = `<div class="card empty"><h2>Review queue is empty</h2><p>Every processed document either went straight through or has been reviewed.</p><a class="btn" href="#/inbox">Back to inbox</a></div>`;
    return;
  }
  const [doc, sc] = await Promise.all([api("/api/documents/" + id), schemas()]);
  if (doc.status === "queued" || doc.status === "processing") {
    app.innerHTML = `<div class="card empty"><span class="badge b-info spin">Processing</span><p>Document #${doc.id} (${esc(doc.filename)}) is being read…</p></div>`;
    pollTimer = setTimeout(() => viewReview(id), 1500); return;
  }
  Object.assign(R, { doc, sc, page: 0, zoom: 1, active: null, t0: performance.now(),
    type: doc.doc_type || "other", form: structuredClone(doc.final || doc.extracted || {}), checks: doc.validation || [] });
  const readonly = ["approved", "auto_approved", "rejected"].includes(doc.status);
  R.readonly = readonly;
  app.innerHTML = h`
    <div class="review">
      <div class="card viewer">
        <div class="viewer-bar">
          <a href="#/inbox" class="btn" style="padding:4px 10px">←</a>
          <b class="truncate" style="max-width:320px">${esc(doc.filename)}</b>
          <span id="pages"></span><div class="spacer"></div>
          <button id="zo" title="Zoom out">−</button><button id="zf">Fit</button><button id="zi" title="Zoom in">+</button>
          <a class="btn" style="padding:4px 10px" href="/api/documents/${doc.id}/original" target="_blank">Original</a>
        </div>
        <div class="canvas" id="canvas"><div class="pagewrap" id="pagewrap"><img id="pageimg" alt="page"><svg id="overlay" viewBox="0 0 1 1" preserveAspectRatio="none"></svg></div></div>
      </div>
      <div class="card panel">
        <div class="panel-head">
          <div class="row" style="gap:10px"><span class="muted">#${doc.id}</span>${badge(doc.status, doc.audit)}<div class="spacer"></div>
            <select id="dtype" style="width:auto" ${readonly ? "disabled" : ""}>${sc.types.map((t) => `<option value="${t}" ${t === R.type ? "selected" : ""}>${pretty(t)}</option>`).join("")}</select>
            <span class="muted" title="classification confidence">${doc.doc_type_confidence != null ? pct(doc.doc_type_confidence, 0) : ""}</span></div>
          ${doc.routing_reason ? `<div class="reason">${esc(doc.routing_reason)}</div>` : ""}
          ${doc.error ? `<div class="reason" style="color:var(--critical)"><b>Error:</b> <span class="mono">${esc(doc.error.split("\n")[0])}</span></div>` : ""}
        </div>
        <div class="panel-body" id="pbody"></div>
        <div class="panel-foot">
          ${readonly ? `<span class="muted">${doc.status === "auto_approved" ? "Went straight through — no human touched it." : `Reviewed by ${esc(doc.reviewer || "—")}`}${doc.corrections?.length ? ` · ${doc.corrections.length} correction(s)` : ""}</span><div class="spacer"></div>
            <button id="reopen">Edit again</button>` :
            `<button class="primary" id="approve">Approve <kbd>Ctrl ↵</kbd></button><button id="reject" class="danger">Reject</button>
             <span class="muted" style="font-size:12px"><kbd>Alt N</kbd> next uncertain field</span><div class="spacer"></div>`}
          <button id="reproc" title="Run the pipeline again">Re-run</button>
          ${doc.next_review_id ? `<a class="btn" href="#/review/${doc.next_review_id}">Next →</a>` : ""}
        </div>
      </div>
    </div>`;
  $("#pages").innerHTML = doc.pages > 1 ? Array.from({ length: doc.pages }, (_, i) => `<button data-p="${i}" style="padding:2px 9px">${i + 1}</button>`).join(" ") : "";
  $("#pages").onclick = (e) => { const b = e.target.closest("[data-p]"); if (b) showPage(+b.dataset.p); };
  $("#zi").onclick = () => setZoom(R.zoom * 1.25); $("#zo").onclick = () => setZoom(R.zoom / 1.25); $("#zf").onclick = () => setZoom(1);
  $("#dtype").onchange = (e) => { R.type = e.target.value; R.form = remap(R.form, R.type); renderForm(); revalidate(); };
  $("#reproc").onclick = async () => { await api(`/api/documents/${doc.id}/reprocess`, { method: "POST" }); toast("Re-running pipeline…"); viewReview(doc.id); };
  if (readonly) $("#reopen").onclick = () => { R.readonly = false; doc.status = "needs_review"; viewReviewEditable(); };
  else bindReviewActions();
  showPage(0); renderForm();
  window.onresize = () => setZoom(R.zoom);
  if (!readonly) setTimeout(() => focusNextUncertain(), 50);
}
function viewReviewEditable() {
  const f = $(".panel-foot");
  f.innerHTML = `<button class="primary" id="approve">Approve <kbd>Ctrl ↵</kbd></button><button id="reject" class="danger">Reject</button><div class="spacer"></div>`;
  $("#dtype").disabled = false; bindReviewActions(); renderForm();
}
function bindReviewActions() {
  $("#approve").onclick = () => submitReview("approve");
  $("#reject").onclick = () => submitReview("reject");
  document.onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); submitReview("approve"); }
    if (e.altKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); focusNextUncertain(); }
  };
}
function remap(form, type) {
  const fields = R.sc.schemas[type].fields, out = {};
  for (const k of Object.keys(fields)) out[k] = form[k] !== undefined ? form[k] : (fields[k].kind === "list" ? [] : null);
  if (out.line_items && fields.line_items) out.line_items = (out.line_items || []).map((li) => Object.fromEntries(fields.line_items.columns.map((c) => [c, li[c] ?? null])));
  return out;
}
function setZoom(z) {
  R.zoom = Math.max(0.4, Math.min(z, 4));
  const cv = $("#canvas"); if (!cv) return;
  const cw = cv.clientWidth - 32;
  $("#pagewrap").style.width = cw * R.zoom + "px";
}
function showPage(p) {
  R.page = p;
  $("#pageimg").src = `/api/documents/${R.doc.id}/pages/${p}`;
  $$("#pages [data-p]").forEach((b) => b.classList.toggle("primary", +b.dataset.p === p));
  setZoom(R.zoom); drawBoxes();
}
function drawBoxes() {
  const boxes = R.doc.field_boxes || {}, conf = R.doc.field_confidence || {}, thr = CONFIG?.auto_approve_threshold ?? 0.9;
  $("#overlay").innerHTML = Object.entries(boxes).filter(([, b]) => b.page === R.page).map(([path, b]) => {
    const [x0, y0, x1, y1] = b.bbox, pad = 0.003;
    return `<rect class="box ${conf[path] < thr ? "low" : ""} ${path === R.active ? "active" : ""}" data-path="${esc(path)}" x="${x0 - pad}" y="${y0 - pad}" width="${x1 - x0 + 2 * pad}" height="${y1 - y0 + 2 * pad}" rx="0.003"><title>${esc(path)}</title></rect>`;
  }).join("");
  $$("#overlay .box").forEach((r) => (r.onclick = () => { const inp = $(`input[data-path="${CSS.escape(r.dataset.path)}"]`, $("#pbody")); if (inp) inp.focus(); }));
}
function setActive(path) {
  R.active = path;
  $$(".field, .lines tr").forEach((el) => el.classList.remove("active"));
  const inp = path && $(`input[data-path="${CSS.escape(path)}"]`, $("#pbody"));
  inp?.closest(".field, tr")?.classList.add("active");
  const b = (R.doc.field_boxes || {})[path];
  if (b && b.page !== R.page) showPage(b.page); else drawBoxes();
  if (b) {
    const r = $(`#overlay [data-path="${CSS.escape(path)}"]`), cv = $("#canvas");
    if (r) { const rb = r.getBoundingClientRect(), cb = cv.getBoundingClientRect();
      if (rb.top < cb.top + 40 || rb.bottom > cb.bottom - 40) cv.scrollBy({ top: rb.top - cb.top - cb.height / 3, behavior: "smooth" }); }
  }
}
const getPath = (obj, path) => path.split(/\.|\[|\]/).filter(Boolean).reduce((o, k) => (o == null ? undefined : o[k]), obj);
function setPath(obj, path, v) {
  const ks = path.split(/\.|\[|\]/).filter(Boolean); let o = obj;
  ks.slice(0, -1).forEach((k) => (o = o[k])); o[ks[ks.length - 1]] = v;
}
function parseNum(s) {
  s = String(s).trim().replace(/[^\d,.\-]/g, ""); if (!s) return null;
  const lc = s.lastIndexOf(","), ld = s.lastIndexOf(".");
  if (lc > -1 && ld > -1) s = lc > ld ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  else if (lc > -1) s = /,\d{1,2}$/.test(s) ? s.replace(",", ".") : s.replace(/,/g, "");
  const n = Number(s); return isNaN(n) ? null : n;
}
function confCell(path) {
  const orig = getPath(R.doc.extracted || {}, path), cur = getPath(R.form, path);
  if (R.doc.extracted && norm(orig) !== norm(cur)) return `<span class="conf c-mid" title="you changed this">edited</span>`;
  const c = (R.doc.field_confidence || {})[path]; if (c == null) return `<span class="conf muted">—</span>`;
  const thr = CONFIG?.auto_approve_threshold ?? 0.9, cls = c >= thr ? "c-hi" : c >= 0.6 ? "c-mid" : "c-lo";
  const col = c >= thr ? "var(--good)" : c >= 0.6 ? "var(--warning)" : "var(--critical)";
  return `<span class="conf ${cls}" title="model confidence">${Math.round(c * 100)}<span class="bar"><i style="width:${c * 100}%;background:${col}"></i></span></span>`;
}
const norm = (v) => v == null || v === "" ? null : typeof v === "number" ? Math.round(v * 100) / 100 : String(v).trim();
function renderForm() {
  const s = R.sc.schemas[R.type], crit = new Set(s.critical), ro = R.readonly ? "readonly" : "";
  const errFields = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
  let html = `<div class="section-title">Validation</div><ul class="checks" id="checks"></ul><div class="section-title">Fields</div>`;
  for (const k of s.order) {
    const f = s.fields[k];
    if (f.kind === "list") continue;
    const v = R.form[k];
    html += `<div class="field ${errFields.has(k) ? "err" : ""} ${R.doc.extracted && norm(getPath(R.doc.extracted, k)) !== norm(v) ? "changed" : ""}">
      <label title="${esc(f.description || "")}">${pretty(k)}${crit.has(k) ? '<span class="crit" title="critical field">*</span>' : ""}</label>
      <input data-path="${k}" data-kind="${f.kind}" value="${esc(v ?? "")}" ${ro} placeholder="—" class="${f.kind === "number" ? "num" : ""}">
      <span data-conf="${k}">${confCell(k)}</span></div>`;
  }
  if (s.fields.line_items) {
    const cols = s.fields.line_items.columns, items = R.form.line_items || [];
    html += `<div class="section-title">Line items (${items.length})</div><table class="lines"><thead><tr><th></th>${cols.map((c) => `<th class="${c === "description" ? "" : "num"}">${pretty(c).replace("Unit price", "Price").replace("Vat rate", "VAT %").replace("Quantity", "Qty")}</th>`).join("")}<th></th></tr></thead><tbody>
      ${items.map((li, i) => `<tr>${(() => { const ps = cols.map((c) => `line_items[${i}].${c}`); const cs = ps.map((p) => (R.doc.field_confidence || {})[p]).filter((x) => x != null); const m = cs.length ? Math.min(...cs) : null;
        const thr = CONFIG?.auto_approve_threshold ?? 0.9; return `<td class="cf"><i title="lowest field confidence in row" style="background:${m == null ? "var(--grid)" : m >= thr ? "var(--good)" : m >= 0.6 ? "var(--warning)" : "var(--critical)"}"></i></td>`; })()}
        ${cols.map((c) => { const p = `line_items[${i}].${c}`; return `<td style="${c === "description" ? "width:42%" : ""}"><input data-path="${p}" data-kind="${c === "description" || c === "sku" ? "text" : "number"}" class="${c === "description" || c === "sku" ? "" : "num"} ${errFields.has(p) ? "err" : ""}" value="${esc(li[c] ?? "")}" ${ro}></td>`; }).join("")}
        <td>${R.readonly ? "" : `<button class="xbtn" data-del="${i}" title="remove row">✕</button>`}</td></tr>`).join("")}
      </tbody></table>${R.readonly ? "" : `<button id="addrow" style="margin-top:6px;padding:3px 10px;font-size:12.5px">+ Add row</button>`}`;
  }
  html += `<div class="section-title">Processing</div><div class="kv" style="font-size:12.5px">
    <div>Model</div><div class="mono">${esc(R.doc.model || "—")}${R.doc.tiers_tried > 1 ? ` <span class="badge b-info">escalated ×${R.doc.tiers_tried - 1}</span>` : ""}</div>
    <div>Tokens in / out</div><div>${R.doc.tokens_in} / ${R.doc.tokens_out}</div>
    <div>Cost</div><div>${usd(R.doc.cost_usd)}</div><div>Latency</div><div>${(R.doc.latency_ms / 1000).toFixed(2)} s</div>
    <div>Payment QR</div><div>${qrLine(R.doc.payment_qr)}</div>
    ${R.doc.paid_at ? `<div>Paid</div><div>${esc(R.doc.paid_at.slice(0, 10))}</div>` : ""}
    ${R.doc.corrections?.length ? `<div>Corrections</div><div>${R.doc.corrections.map((c) => `<div class="mono">${esc(c.field)}: ${esc(c.from ?? "∅")} → <b>${esc(c.to ?? "∅")}</b></div>`).join("")}</div>` : ""}</div>
    ${R.doc.events?.length ? `<div class="section-title">History</div><ol class="timeline">${R.doc.events.map(eventItem).join("")}</ol>` : ""}`;
  $("#pbody").innerHTML = html;
  renderChecks();
  $$("#pbody [data-path]").forEach((inp) => {
    inp.onfocus = () => setActive(inp.dataset.path);
    inp.oninput = () => {
      const v = inp.dataset.kind === "number" ? parseNum(inp.value) : (inp.value.trim() === "" ? null : inp.value);
      setPath(R.form, inp.dataset.path, v);
      const cc = $(`[data-conf="${CSS.escape(inp.dataset.path)}"]`); if (cc) cc.innerHTML = confCell(inp.dataset.path);
      inp.closest(".field")?.classList.toggle("changed", R.doc.extracted && norm(getPath(R.doc.extracted, inp.dataset.path)) !== norm(v));
      clearTimeout(R.vt); R.vt = setTimeout(revalidate, 350);
    };
  });
  $$("[data-del]").forEach((b) => (b.onclick = () => { R.form.line_items.splice(+b.dataset.del, 1); renderForm(); revalidate(); }));
  const add = $("#addrow"); if (add) add.onclick = () => { const cols = R.sc.schemas[R.type].fields.line_items.columns; (R.form.line_items ||= []).push(Object.fromEntries(cols.map((c) => [c, null]))); renderForm(); };
}
function qrLine(q) {
  if (!q) return `<span class="muted">none found</span>`;
  const name = q.format === "swiss_qr" ? "Swiss QR-bill" : "EPC GiroCode";
  return `<span class="badge b-info">${name}</span> <span class="mono">${esc(q.iban || "")}</span>${q.amount != null ? ` · ${money(q.amount, q.currency)}` : ""}${q.reference ? ` · <span class="mono">${esc(q.reference)}</span>` : ""}`;
}
const ACTION_LABEL = { received: "Received", processed: "Processed", failed: "Failed", qa_audit: "Sampled for QA", approved: "Approved", rejected: "Rejected",
  exported: "Exported", paid: "Marked paid", unpaid: "Payment mark removed", reprocess: "Re-run", deleted: "Deleted",
  vendor_blocked: "Vendor blocked", vendor_unblocked: "Vendor unblocked" };
function eventItem(e) {
  return `<li><span class="t muted" title="${esc(e.at)}">${esc(new Date(e.at).toLocaleString())}</span><b>${esc(ACTION_LABEL[e.action] || e.action)}</b>` +
    `${e.actor && e.actor !== "system" ? ` <span class="muted">by ${esc(e.actor)}</span>` : ""}${e.detail ? `<div class="d">${esc(e.detail)}</div>` : ""}</li>`;
}
function renderChecks() {
  const order = { error: 0, warning: 1 };
  const cs = [...R.checks].sort((a, b) => (a.passed - b.passed) || ((order[a.severity] ?? 2) - (order[b.severity] ?? 2)));
  const item = (c) => {
    const cls = c.passed ? "" : c.severity === "error" ? "fail" : "warn";
    const ico = c.passed ? `<span class="ico ok" aria-label="passed">✓</span>` : c.severity === "error" ? `<span class="ico fail" aria-label="failed">!</span>` : `<span class="ico warn" aria-label="warning">!</span>`;
    return `<li class="${cls}" data-fields="${esc(c.fields.join(","))}">${ico}<span>${esc(c.message)}</span></li>`;
  };
  const open = cs.filter((c) => !c.passed), ok = cs.filter((c) => c.passed);
  $("#checks").innerHTML = !cs.length ? `<li class="muted">No rules for this document type.</li>` :
    open.map(item).join("") + (ok.length ? `<li class="okline"><span class="ico ok">✓</span><span><a href="#" id="showok">${ok.length} checks passed</a></span></li>` +
      `<div id="oklist" ${R.showOk ? "" : "hidden"}>${ok.map(item).join("")}</div>` : "");
  const so = $("#showok"); if (so) so.onclick = (e) => { e.preventDefault(); R.showOk = !R.showOk; $("#oklist").hidden = !R.showOk; };
  $$("#checks li[data-fields]").forEach((li) => (li.onclick = () => { const f = li.dataset.fields.split(",")[0]; const inp = $(`input[data-path="${CSS.escape(f)}"]`, $("#pbody")); inp?.focus(); }));
}
async function revalidate() {
  try {
    const r = await api(`/api/documents/${R.doc.id}/validate`, { method: "POST", body: { doc_type: R.type, data: R.form } });
    R.checks = r.validation; renderChecks();
    const err = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
    $$("#pbody [data-path]").forEach((inp) => { const f = inp.closest(".field"); (f || inp).classList.toggle("err", err.has(inp.dataset.path)); });
  } catch (e) { /* ignore transient */ }
}
function focusNextUncertain() {
  const thr = CONFIG?.auto_approve_threshold ?? 0.9, conf = R.doc.field_confidence || {};
  const err = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
  const inputs = $$("#pbody [data-path]");
  const cur = inputs.findIndex((i) => i.dataset.path === R.active);
  const crit = new Set([...(R.sc.schemas[R.type].critical || []), "vendor_iban", "po_number"]);
  // failing checks first, then low-confidence values; skip empty optional fields
  const bad = (i) => err.has(i.dataset.path) || ((conf[i.dataset.path] ?? 1) < thr && (i.value !== "" || crit.has(i.dataset.path)));
  const next = inputs.slice(cur + 1).find(bad) || inputs.find(bad);
  if (next) { next.focus(); next.select?.(); }
}
async function submitReview(action) {
  if (R.busy) return; R.busy = true;
  try {
    const failing = R.checks.filter((c) => !c.passed && c.severity === "error");
    if (action === "approve" && failing.length) {
      if (!R.warned) { R.warned = true; toast(`${failing.length} check(s) still failing — press Approve again to approve anyway`, 3500); return; }
    }
    await api(`/api/documents/${R.doc.id}/review`, { method: "POST", body: { action, doc_type: R.type, data: R.form, reviewer: localStorageGet("reviewer") || "reviewer", seconds: (performance.now() - R.t0) / 1000 } });
    toast(action === "approve" ? `Approved #${R.doc.id} in ${((performance.now() - R.t0) / 1000).toFixed(0)} s` : `Rejected #${R.doc.id}`);
    const n = await api("/api/review/next");
    location.hash = n.id ? "#/review/" + n.id : "#/inbox";
  } catch (e) { toast("Error: " + e.message, 5000); } finally { R.busy = false; }
}
function localStorageGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localStorageSet(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }

// ------------------------------------------------------------------ dashboard
let dashDays = 30;
async function viewDashboard() {
  const m = await api("/api/metrics?days=" + dashDays);
  const manualMin = Number(localStorageGet("manualMin") || 4), rate = Number(localStorageGet("hourlyRate") || 35);
  const savedH = Math.max(0, m.processed * manualMin / 60 - m.review_seconds.total_minutes / 60);
  const budgetPct = m.cost.monthly_budget ? m.cost.month_spend / m.cost.monthly_budget : 0;
  app.innerHTML = h`
    <div class="row" style="margin-bottom:14px"><div><h1>Dashboard</h1><p class="sub" style="margin:0">${m.processed} documents processed in the last ${m.window_days} days</p></div><div class="spacer"></div>
      <div class="chips" id="range">${[7, 30, 90].map((d) => `<span class="chip ${d === dashDays ? "on" : ""}" data-d="${d}">${d} days</span>`).join("")}</div></div>
    <div class="grid tiles">
      ${tile("Straight-through rate", pct(m.stp_rate), "auto-approved, no human touch")}
      ${tile("Audited auto-approvals correct", m.audit_clean_rate == null ? "—" : pct(m.audit_clean_rate), m.audited ? `${m.audited} randomly audited` : "no audits yet (audit rate " + pct(CONFIG?.audit_rate ?? 0, 0) + ")")}
      ${tile("Cost per 1,000 docs", usd(m.cost.per_1000), `${usd(m.cost.per_doc)} per document`)}
      ${tile("Latency p50 / p95", m.latency_ms.p50 == null ? "—" : (m.latency_ms.p50 / 1000).toFixed(1) + " s", m.latency_ms.p95 == null ? "" : "p95 " + (m.latency_ms.p95 / 1000).toFixed(1) + " s")}
      ${tile("Median review time", m.review_seconds.p50 == null ? "—" : m.review_seconds.p50.toFixed(0) + " s", `${m.reviewed_docs} documents reviewed`)}
      <div class="card tile"><div class="k">Monthly model spend</div><div class="v">${usd(m.cost.month_spend)}</div><div class="d">of ${usd(m.cost.monthly_budget)} budget</div><div class="meter" title="${pct(budgetPct)}"><i style="width:${Math.min(100, budgetPct * 100)}%;background:${budgetPct > 0.9 ? "var(--critical)" : budgetPct > 0.7 ? "var(--warning)" : "var(--series-1)"}"></i></div></div>
    </div>
    <div class="grid charts">
      <div class="card chart"><h2>Documents per day</h2><div id="c-vol"></div></div>
      <div class="card chart"><h2>Straight-through rate per day</h2><div id="c-stp"></div></div>
      <div class="card"><h2>Accuracy per field <span class="muted" style="font-weight:400;font-size:12.5px">— share of reviewed docs where the field needed no correction</span></h2><div id="c-acc"></div></div>
      <div class="card"><h2>Why documents went to review</h2><div id="c-checks"></div>
        <h2 style="margin-top:18px">Model tiers used</h2><div id="c-tiers"></div></div>
      <div class="card"><h2>Value estimate</h2>
        <div class="row" style="gap:10px;margin-bottom:12px;font-size:13px"><label>Manual minutes/doc <input id="mm" type="number" value="${manualMin}" style="width:70px"></label>
          <label>Loaded cost €/h <input id="hr" type="number" value="${rate}" style="width:70px"></label></div>
        <div class="kv"><div>Hours saved (window)</div><div><b>${savedH.toFixed(1)} h</b></div>
          <div>Labour value</div><div><b>€${(savedH * rate).toFixed(0)}</b></div>
          <div>Model + infra spend (window)</div><div>${usd(m.cost.window_total)}</div>
          <div>Human review time</div><div>${m.review_seconds.total_minutes.toFixed(1)} min</div></div>
        <p class="muted" style="font-size:12px;margin-bottom:0">Hours saved = docs × manual minutes − actual review minutes. Field accuracy is measured on human-reviewed documents; audited auto-approvals estimate straight-through precision.</p></div>
      <div class="card"><h2>Volume by type & status</h2><div id="c-types"></div></div>
    </div>`;
  $("#range").onclick = (e) => { const c = e.target.closest("[data-d]"); if (c) { dashDays = +c.dataset.d; viewDashboard(); } };
  $("#mm").onchange = (e) => { localStorageSet("manualMin", e.target.value); viewDashboard(); };
  $("#hr").onchange = (e) => { localStorageSet("hourlyRate", e.target.value); viewDashboard(); };
  // zero-fill the whole window so the x-axis is real time, not just days with data
  const byDate = Object.fromEntries(m.series.map((x) => [x.date, x]));
  const days = Array.from({ length: m.window_days }, (_, i) => { const d = new Date(Date.now() - (m.window_days - 1 - i) * 864e5); return d.toISOString().slice(0, 10); });
  const full = days.map((d) => byDate[d] || { date: d, docs: 0, auto: 0, review: 0, stp: null });
  barChart($("#c-vol"), full.map((s) => ({ x: s.date.slice(5), v: s.docs, tip: `${s.date}: ${s.docs} docs (${s.auto} auto, ${s.review} review)` })));
  lineChart($("#c-stp"), full.filter((s) => s.docs).map((s) => ({ x: s.date.slice(5), v: s.stp, tip: `${s.date}: ${pct(s.stp)} of ${s.docs} docs` })), { max: 1, fmt: (v) => Math.round(v * 100) + "%" });
  $("#c-acc").innerHTML = m.field_accuracy.length ? m.field_accuracy.slice(0, 14).map((f) => hbar(f.field, f.accuracy, `${pct(f.accuracy, 0)} · n=${f.n}`)).join("") : `<div class="empty">Review some documents to measure field accuracy.</div>`;
  const tot = m.failed_checks.reduce((a, [, n]) => a + n, 0);
  $("#c-checks").innerHTML = m.failed_checks.length ? m.failed_checks.map(([k, n]) => hbar(k, n / tot, `${n}`)).join("") : `<div class="empty">No failed checks.</div>`;
  const tc = m.by_tier.reduce((a, t) => a + t.calls, 0);
  $("#c-tiers").innerHTML = m.by_tier.length ? m.by_tier.map((t) => hbar(t.tier, t.calls / tc, `${t.calls} · ${usd(t.cost)}`)).join("") : `<div class="empty">—</div>`;
  const types = Object.entries(m.by_type), tt = types.reduce((a, [, n]) => a + n, 0);
  $("#c-types").innerHTML = (types.length ? types.map(([k, n]) => hbar(pretty(k || "unknown"), n / tt, `${n}`)).join("") : "") +
    `<div style="margin-top:12px" class="chips">${Object.entries(m.counts).map(([k, n]) => `${badge(k)} <span class="muted" style="margin-right:8px">${n}</span>`).join("")}</div>`;
}
const tile = (k, v, d) => `<div class="card tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`;
const hbar = (label, frac, val) => `<div class="hbar"><span class="truncate mono" title="${esc(label)}">${esc(label)}</span><span class="track"><i style="width:${Math.max(1, frac * 100)}%"></i></span><span class="num" style="text-align:right">${val}</span></div>`;

function tipEl() { let t = $(".tip"); if (!t) { t = document.createElement("div"); t.className = "tip"; t.hidden = true; document.body.appendChild(t); } return t; }
function showTip(e, text) { const t = tipEl(); t.textContent = text; t.hidden = false; t.style.left = e.clientX + 12 + "px"; t.style.top = e.clientY - 34 + "px"; }
function hideTip() { tipEl().hidden = true; }
function axes(W, H, P, max, fmt, data) {
  const ticks = [0, 0.5, 1].map((f) => f * max);
  let s = ticks.map((t) => { const y = H - P.b - (t / max) * (H - P.t - P.b); return `<line class="gl" x1="${P.l}" x2="${W - P.r}" y1="${y}" y2="${y}"/><text class="ax" x="${P.l - 6}" y="${y + 4}" text-anchor="end">${fmt(t)}</text>`; }).join("");
  return s;
}
function barChart(el, data, o = {}) {
  if (!data.length) { el.innerHTML = `<div class="empty">No data yet.</div>`; return; }
  const W = 560, H = 200, P = { l: 34, r: 8, t: 10, b: 24 }, max = Math.max(1, ...data.map((d) => d.v)), fmt = o.fmt || ((v) => Math.round(v));
  const bw = (W - P.l - P.r) / data.length, step = Math.ceil(data.length / 8);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}">${axes(W, H, P, max, fmt, data)}${data.map((d, i) => {
    const bh = (d.v / max) * (H - P.t - P.b), w = Math.max(2, Math.min(28, bw - 2 * Math.min(6, bw * 0.15))), x = P.l + i * bw + (bw - w) / 2, y = H - P.b - bh;
    const r = Math.min(4, w / 2, bh);
    return (bh > 0 ? `<path class="mark" data-i="${i}" d="M${x},${H - P.b} V${y + r} q0,-${r} ${r},-${r} H${x + w - r} q${r},0 ${r},${r} V${H - P.b} Z"/>` : "") + `
<rect data-i="${i}" x="${P.l + i * bw}" y="${P.t}" width="${bw}" height="${H - P.t - P.b}" fill="transparent"/>` +
      (i % step === 0 ? `<text class="ax" x="${P.l + i * bw + bw / 2}" y="${H - 6}" text-anchor="middle">${esc(d.x)}</text>` : "");
  }).join("")}</svg>`;
  $$("[data-i]", el).forEach((r) => { r.onmousemove = (e) => { showTip(e, data[+r.dataset.i].tip); $$(".mark", el).forEach((m) => m.classList.toggle("hl", m.dataset.i === r.dataset.i)); };
    r.onmouseleave = () => { hideTip(); $$(".mark", el).forEach((m) => m.classList.remove("hl")); }; });
}
function lineChart(el, data, o = {}) {
  if (!data.length) { el.innerHTML = `<div class="empty">No data yet.</div>`; return; }
  const W = 560, H = 200, P = { l: 34, r: 12, t: 10, b: 24 }, max = o.max || Math.max(...data.map((d) => d.v)), fmt = o.fmt || ((v) => v);
  const X = (i) => P.l + (data.length === 1 ? (W - P.l - P.r) / 2 : (i / (data.length - 1)) * (W - P.l - P.r)), Y = (v) => H - P.b - (v / max) * (H - P.t - P.b);
  const step = Math.ceil(data.length / 8);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}">${axes(W, H, P, max, fmt, data)}
    <path class="line" d="${data.map((d, i) => (i ? "L" : "M") + X(i) + "," + Y(d.v)).join(" ")}"/>
    ${data.length <= 31 ? data.map((d, i) => `<circle class="dot" cx="${X(i)}" cy="${Y(d.v)}" r="4"/>`).join("") : ""}
    ${data.map((d, i) => (i % step === 0 ? `<text class="ax" x="${X(i)}" y="${H - 6}" text-anchor="middle">${esc(d.x)}</text>` : "")).join("")}
    <line id="xh" class="gl" y1="${P.t}" y2="${H - P.b}" stroke-dasharray="3 3" style="stroke:var(--muted)" visibility="hidden"/>
    <rect id="hit" x="${P.l}" y="${P.t}" width="${W - P.l - P.r}" height="${H - P.t - P.b}" fill="transparent"/></svg>`;
  const svg = $("svg", el), hit = $("#hit", el), xh = $("#xh", el);
  hit.onmousemove = (e) => { const r = svg.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(data.length - 1, Math.round(((x - P.l) / (W - P.l - P.r)) * (data.length - 1))));
    xh.setAttribute("x1", X(i)); xh.setAttribute("x2", X(i)); xh.setAttribute("visibility", "visible"); showTip(e, data[i].tip); };
  hit.onmouseleave = () => { xh.setAttribute("visibility", "hidden"); hideTip(); };
}

// ------------------------------------------------------------------ purchase orders
async function viewPOs() {
  const [pos, vendors] = await Promise.all([api("/api/pos"), api("/api/vendors")]);
  app.innerHTML = h`<h1>Master data</h1><p class="sub">Mirror of your ERP's vendor and PO tables. Invoices are checked against them: known vendor, IBAN on file (bank-detail fraud), PO exists and is open, amount within PO value.</p>
    <div class="card" style="margin-bottom:16px"><h2>Vendors</h2><form id="vform" class="row" style="gap:8px;margin-bottom:12px">
      <input name="name" placeholder="Vendor legal name" required><input name="vat_id" placeholder="VAT ID" style="max-width:170px">
      <input name="iban" placeholder="IBAN on file" style="max-width:260px"><button class="primary">Add vendor</button></form>
    ${vendors.length ? h`<table><thead><tr><th>Vendor</th><th>VAT ID</th><th>IBAN on file</th><th>Status</th><th></th></tr></thead><tbody>
      ${vendors.map((v) => `<tr><td>${esc(v.name)}</td><td class="mono">${esc(v.vat_id || "")}</td><td class="mono">${esc(v.iban || "")}</td>
        <td>${v.blocked ? '<span class="badge b-crit">Blocked</span>' : '<span class="badge b-good">Active</span>'}</td>
        <td class="num"><button class="xbtn" data-vblock="${v.id}" data-b="${v.blocked ? 0 : 1}">${v.blocked ? "Unblock" : "Block"}</button> <button class="xbtn" data-vdel="${v.id}">Delete</button></td></tr>`).join("")}</tbody></table>
      <p class="muted" style="font-size:12.5px;margin-bottom:0">Invoices from a blocked vendor, or paid to a blocked vendor's IBAN under any name, never go straight through.</p>`
      : `<div class="empty">No vendors. Without a vendor master, vendor and IBAN checks are skipped.</div>`}</div>
    <h2>Purchase orders</h2>
    <div class="card"><form id="poform" class="row" style="gap:8px;margin-bottom:12px">
      <input name="po_number" placeholder="PO number" required style="max-width:160px"><input name="vendor_name" placeholder="Vendor name" required>
      <input name="amount_total" placeholder="Amount" type="number" step="0.01" required style="max-width:130px">
      <select name="currency" style="max-width:90px"><option>EUR</option><option>USD</option><option>GBP</option><option>CHF</option></select>
      <button class="primary">Add PO</button></form>
    ${pos.length ? h`<table><thead><tr><th>PO number</th><th>Vendor</th><th class="num">Amount</th><th>Status</th><th></th></tr></thead><tbody>
      ${pos.map((p) => `<tr><td class="mono">${esc(p.po_number)}</td><td>${esc(p.vendor_name)}</td><td class="num">${money(p.amount_total, p.currency)}</td><td>${p.status === "open" ? '<span class="badge b-good">Open</span>' : '<span class="badge b-mute">Closed</span>'}</td><td class="num"><button class="xbtn" data-del="${p.id}">Delete</button></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">No POs. "Load sample documents" in the inbox seeds a few.</div>`}</div>`;
  $("#poform").onsubmit = async (e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.amount_total = Number(f.amount_total);
    try { await api("/api/pos", { method: "POST", body: f }); viewPOs(); } catch (er) { toast(er.message); } };
  $$("[data-del]").forEach((b) => (b.onclick = async () => { await api("/api/pos/" + b.dataset.del, { method: "DELETE" }); viewPOs(); }));
  $("#vform").onsubmit = async (e) => { e.preventDefault(); await api("/api/vendors", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); viewPOs(); };
  $$("[data-vdel]").forEach((b) => (b.onclick = async () => { await api("/api/vendors/" + b.dataset.vdel, { method: "DELETE" }); viewPOs(); }));
  $$("[data-vblock]").forEach((b) => (b.onclick = async () => { await api(`/api/vendors/${b.dataset.vblock}/block`, { method: "POST", body: { blocked: b.dataset.b === "1" } }); viewPOs(); }));
}

// ------------------------------------------------------------------ payments (cash-aware payment plan)
const isoToday = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const dayName = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
function payState() {
  let st; try { st = JSON.parse(localStorageGet("payplan") || "{}"); } catch { st = {}; }
  return { start: "", horizon_days: 14, cash: {}, priority: [], ...st };
}
const PAY_STATUS = { pay_today: ["b-good", "Pay today"], scheduled: ["b-good", "On time"], late: ["b-warn", "Late"],
  unfunded: ["b-crit", "Unfunded"], later: ["b-mute", "Later"] };
let PAY = null, payTimer = null;

async function viewPayments() {
  PAY = payState();
  app.innerHTML = h`
    <div class="row" style="margin-bottom:14px"><div><h1>Payments</h1>
      <p class="sub" style="margin:0">Approved, unpaid invoices scheduled against the cash you have. Change a cash assumption and the plan updates.</p></div><div class="spacer"></div>
      <label class="row" style="gap:6px;font-size:13px">Plan from <input type="date" id="pstart" value="${PAY.start || isoToday()}" style="width:auto"></label>
      <div class="chips" id="phorizon">${[7, 14, 30].map((d) => `<span class="chip ${d === PAY.horizon_days ? "on" : ""}" data-d="${d}">${d} days</span>`).join("")}</div></div>
    <div id="pcur"></div><div id="punplanned"></div>`;
  $("#pstart").onchange = (e) => { PAY.start = e.target.value === isoToday() ? "" : e.target.value; replan(); };
  $("#phorizon").onclick = (e) => { const c = e.target.closest("[data-d]"); if (!c) return; PAY.horizon_days = +c.dataset.d;
    $$("#phorizon .chip").forEach((x) => x.classList.toggle("on", x === c)); replan(); };
  await replan(true);
}
function replan(now) {
  clearTimeout(payTimer);
  localStorageSet("payplan", JSON.stringify(PAY));
  const run = async () => {
    const body = { start: PAY.start || isoToday(), horizon_days: PAY.horizon_days, priority: PAY.priority,
      cash: Object.fromEntries(Object.entries(PAY.cash).map(([c, v]) => [c, { opening: Number(v.opening) || 0,
        inflows: (v.inflows || []).filter((i) => i.date && Number(i.amount)).map((i) => ({ date: i.date, amount: Number(i.amount) })) }])) };
    renderPlan(await api("/api/payplan", { method: "POST", body }));
  };
  return now ? run() : (payTimer = setTimeout(run, 250));
}
function renderPlan(p) {
  const curs = Object.keys(p.currencies);
  const box = $("#pcur"); if (!box) return;
  if (!curs.length) box.innerHTML = `<div class="card empty">No approved, unpaid invoices with a due date. Approve some invoices in the review queue first.</div>`;
  for (const c of curs) {
    PAY.cash[c] ||= { opening: 0, inflows: [] };
    let card = $(`[data-cur="${c}"]`, box);
    if (!card) { // inputs are rendered once so typing keeps focus; results re-render on every plan
      card = document.createElement("div"); card.className = "card paycard"; card.dataset.cur = c; box.appendChild(card);
      card.innerHTML = `<div class="paygrid"><div class="cashin"><h2>${esc(c)} cash</h2>
        <label>Available today<input class="num" data-k="opening" type="number" step="0.01" value="${esc(PAY.cash[c].opening)}"></label>
        <div class="section-title" style="margin-top:12px">Expected inflows</div><div data-inflows></div>
        <button data-addin style="padding:3px 10px;font-size:12.5px;margin-top:6px">+ Add inflow</button></div><div data-res></div></div>`;
      const renderIn = () => { $("[data-inflows]", card).innerHTML = PAY.cash[c].inflows.map((i, n) => `<div class="row inflow" style="gap:6px">
        <input type="date" data-i="${n}" data-f="date" value="${esc(i.date || "")}"><input class="num" type="number" step="0.01" placeholder="amount" data-i="${n}" data-f="amount" value="${esc(i.amount ?? "")}">
        <button class="xbtn" data-rm="${n}" title="remove">✕</button></div>`).join("") || `<div class="muted" style="font-size:12.5px">None. Add confirmed incoming payments by date.</div>`; };
      renderIn();
      card.addEventListener("input", (e) => {
        const t = e.target;
        if (t.dataset.k === "opening") PAY.cash[c].opening = t.value;
        else if (t.dataset.f) PAY.cash[c].inflows[+t.dataset.i][t.dataset.f] = t.value;
        else return;
        replan();
      });
      card.addEventListener("click", (e) => {
        if (e.target.closest("[data-addin]")) { PAY.cash[c].inflows.push({ date: isoToday(), amount: "" }); renderIn(); }
        const rm = e.target.closest("[data-rm]"); if (rm) { PAY.cash[c].inflows.splice(+rm.dataset.rm, 1); renderIn(); replan(); }
      });
    }
    renderCurrency(card, c, p.currencies[c]);
  }
  $$("[data-cur]", box).forEach((el) => { if (!curs.includes(el.dataset.cur)) el.remove(); });
  $("#punplanned").innerHTML = p.unplanned.length ? h`<div class="card" style="margin-top:16px"><h2>Not in the plan (${p.unplanned.length})</h2><table><tbody>
    ${p.unplanned.map((u) => `<tr class="click" data-doc="${u.id}"><td class="muted">#${u.id}</td><td>${esc(u.vendor || "")}</td><td class="mono">${esc(u.number || "")}</td>
      <td class="num">${money(u.amount, u.currency)}</td><td class="muted">${esc(u.reason)}</td></tr>`).join("")}</tbody></table></div>` : "";
  $$("#punplanned [data-doc]").forEach((tr) => (tr.onclick = () => (location.hash = "#/review/" + tr.dataset.doc)));
}
function renderCurrency(card, c, r) {
  const s = r.summary, res = $("[data-res]", card);
  const sh = r.first_shortfall;
  const banner = sh
    ? `<div class="banner warn"><b>${money(sh.amount, c)} short on ${dayName(sh.date)}</b> · ${s.late} late, ${s.unfunded} unfunded.
        ${r.extra_cash_needed > 0 ? `Find <b>${money(r.extra_cash_needed, c)}</b> by ${dayName(sh.date)} to pay every invoice on time.` : ""}</div>`
    : s.invoices
      ? `<div class="banner ok"><b>All ${s.invoices} invoice(s) due in the window are funded on time.</b>${s.later ? ` ${s.later} more fall due later.` : ""}</div>`
      : `<div class="banner ok"><b>Nothing falls due in the next ${r.daily.length} days.</b>${s.later ? ` ${s.later} invoice(s) fall due later: widen the window to plan them.` : ""}</div>`;
  const today = r.rows.filter((x) => x.status === "pay_today");
  res.innerHTML = h`${banner}
    <div class="row" style="gap:18px;margin:10px 0 4px;font-size:13px;flex-wrap:wrap">
      <span>Due in window <b>${money(s.due_in_window, c)}</b></span><span>Pay today <b>${money(s.pay_today, c)}</b></span>
      <span class="spacer"></span>${today.length ? `<button class="primary" data-paytoday>Mark today's ${today.length} payment(s) as paid</button>` : ""}</div>
    ${s.invoices ? `<div class="chart paychart" data-chart title="cash balance per day after planned payments"></div>` : ""}
    <table><thead><tr><th title="pay this supplier first">★</th><th>Vendor</th><th>Invoice</th><th>Due</th><th class="num">Amount</th><th>Pay on</th><th>Status</th><th></th></tr></thead><tbody>
      ${r.rows.map((x) => { const [cls, lab] = PAY_STATUS[x.status] || ["b-mute", x.status]; return `<tr class="click" data-doc="${x.id}">
        <td><button class="star ${x.priority ? "on" : ""}" data-prio="${x.id}" title="${x.priority ? "remove priority" : "pay this supplier first"}">${x.priority ? "★" : "☆"}</button></td>
        <td class="truncate" style="max-width:220px">${esc(x.vendor || "")}</td><td class="mono">${esc(x.number || "")}</td>
        <td>${x.due ? dayName(x.due) : "—"}${x.overdue_days ? ` <span class="badge b-crit">${x.overdue_days} d overdue</span>` : ""}</td>
        <td class="num">${money(x.amount)}</td><td>${x.pay_on ? dayName(x.pay_on) : "—"}</td>
        <td><span class="badge ${cls}">${lab}</span></td><td class="muted" style="font-size:12.5px">${esc(x.note)}</td></tr>`; }).join("")}</tbody></table>`;
  if (s.invoices) barChart($("[data-chart]", res), r.daily.map((d) => ({ x: d.date.slice(5), v: Math.max(0, d.balance),
    tip: `${d.date}: balance ${money(d.balance, c)} · in ${money(d.inflow)} · paid ${money(d.payments)}${d.shortfall ? ` · short ${money(d.shortfall)}` : ""}` })),
    { fmt: (v) => v >= 1000 ? Math.round(v / 1000) + "k" : Math.round(v) });
  $$("[data-doc]", res).forEach((tr) => (tr.onclick = (e) => { if (!e.target.closest("button")) location.hash = "#/review/" + tr.dataset.doc; }));
  $$("[data-prio]", res).forEach((b) => (b.onclick = () => { const id = +b.dataset.prio;
    PAY.priority = PAY.priority.includes(id) ? PAY.priority.filter((x) => x !== id) : [...PAY.priority, id]; replan(true); }));
  const pt = $("[data-paytoday]", res);
  if (pt) pt.onclick = async () => {
    if (!confirm(`Mark ${today.length} invoice(s), ${money(s.pay_today, c)}, as paid today? They leave the plan and are logged in the audit trail.`)) return;
    await api("/api/payments/mark-paid", { method: "POST", body: { ids: today.map((x) => x.id), paid_on: PAY.start || isoToday(), reviewer: localStorageGet("reviewer") || "reviewer" } });
    toast(`${today.length} payment(s) marked as paid`); replan(true);
  };
}

// ------------------------------------------------------------------ audit log
let auditFilter = "";
async function viewAudit() {
  const ev = await api("/api/events?limit=500" + (auditFilter ? "&action=" + auditFilter : ""));
  const filters = [["", "All"], ["approved,rejected", "Reviews"], ["processed,failed", "Processing"], ["paid,unpaid", "Payments"],
    ["vendor_blocked,vendor_unblocked", "Vendor changes"], ["received,deleted", "Intake"]];
  app.innerHTML = h`<h1>Audit log</h1><p class="sub">Append-only: every document received, decision taken, correction made and payment marked, with who and when.</p>
    <div class="card"><div class="chips" style="margin-bottom:10px">${filters.map(([v, l]) => `<span class="chip ${v === auditFilter ? "on" : ""}" data-v="${v}">${l}</span>`).join("")}</div>
    ${ev.length ? h`<table><thead><tr><th>When</th><th>Doc</th><th>Event</th><th>By</th><th>Detail</th></tr></thead><tbody>
      ${ev.map((e) => `<tr class="${e.document_id ? "click" : ""}" data-doc="${e.document_id ?? ""}"><td class="muted" style="white-space:nowrap">${esc(new Date(e.at).toLocaleString())}</td>
        <td class="muted">${e.document_id ? "#" + e.document_id : ""}</td><td style="white-space:nowrap"><b>${esc(ACTION_LABEL[e.action] || e.action)}</b></td>
        <td>${esc(e.actor)}</td><td class="muted" style="font-size:12.5px">${esc(e.detail || "")}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">No events yet.</div>`}</div>`;
  $$(".chips .chip", app).forEach((c) => (c.onclick = () => { auditFilter = c.dataset.v; viewAudit(); }));
  $$("tr[data-doc]", app).forEach((tr) => { if (tr.dataset.doc) tr.onclick = () => (location.hash = "#/review/" + tr.dataset.doc); });
}

// ------------------------------------------------------------------ settings / integrations
async function viewSettings() {
  CONFIG = await api("/api/config");
  const c = CONFIG, origin = location.origin;
  app.innerHTML = h`<h1>Integrations</h1><p class="sub">How documents get in, how data gets out to your ERP, and how the model improves.</p>
  <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(460px,1fr))">
    <div class="card"><h2>Pipeline</h2><div class="kv">
      <div>Provider</div><div class="mono">${esc(c.provider)}</div>
      <div>Model cascade</div><div>${c.tiers.map((t, i) => `<div class="mono">${i + 1}. ${esc(t.name)} — ${esc(t.model)} <span class="muted">${esc(t.base_url)}</span></div>`).join("")}</div>
      <div>Classifier</div><div class="mono">${esc(c.classifier)}</div>
      <div>Auto-approve threshold</div><div>${c.auto_approve_threshold}</div>
      <div>QA audit rate</div><div>${pct(c.audit_rate, 0)} of auto-approved docs</div>
      <div>Queue</div><div>${esc(c.queue)}${c.queue_depth != null ? ` · ${c.queue_depth} waiting` : ""}</div>
      <div>Budget (this month)</div><div>${usd(c.month_spend_usd)} of ${usd(c.monthly_budget_usd)}</div>
      <div>API access</div><div>${c.auth ? '<span class="badge b-good">API key required</span>' : '<span class="badge b-warn">open: set DOCFLOW_API_KEY before exposing it</span>'}</div>
      <div>Grounding guard</div><div>${c.require_grounding ? "on: documents with no text layer or OCR always go to review" : '<span class="badge b-warn">off</span>'}</div>
      <div>Reviewer name</div><div><input id="rev" value="${esc(localStorageGet("reviewer") || "")}" placeholder="shown on approvals" style="max-width:220px"></div></div>
      <p class="muted" style="font-size:12.5px">Configured with <span class="mono">DOCFLOW_*</span> environment variables — see <span class="mono">.env.example</span>.</p></div>
    <div class="card"><h2>Get data into your ERP</h2>
      <p>Push: ${c.webhook ? '<span class="badge b-good">webhook configured</span>' : '<span class="badge b-mute">no webhook</span>'} — every approved document is POSTed as JSON, HMAC-signed.</p>
      <p>Pull (batch import):</p><div class="row" style="gap:8px;flex-wrap:wrap">
        <a class="btn" href="/api/export.csv?doc_type=invoice">Invoices CSV</a><a class="btn" href="/api/export.csv?doc_type=receipt">Receipts CSV</a>
        <a class="btn" href="/api/export.json" target="_blank">All approved (JSON)</a><a class="btn" href="/docs" target="_blank">API docs</a></div>
      <pre class="code">curl ${c.auth ? '-H "X-API-Key: $DOCFLOW_API_KEY" ' : ""}-F "files=@invoice.pdf" ${origin}/api/documents
curl "${origin}/api/export.json?since=2026-01-01T00:00:00"</pre></div>
    <div class="card"><h2>Learning loop</h2>
      <p>Every field a reviewer corrects is stored as labelled data. Export it to fine-tune a small VLM monthly; the eval gate promotes it only if it beats the current model.</p>
      <div class="row" style="gap:8px"><a class="btn" href="/api/training/export.jsonl" target="_blank">Download corrections (JSONL)</a></div>
      <pre class="code">uv run docflow-train data/train_2026_11
uv run --group train python scripts/finetune_qwen_vl.py data/train_2026_11
uv run python eval/run_eval.py --dataset jsonl:data/train_2026_11/val.jsonl --systems vlm</pre></div>
    <div class="card"><h2>Email intake</h2><p>Point vendors (or a forwarding rule) at a dedicated mailbox. Attachments become documents.</p>
      <pre class="code">DOCFLOW_IMAP_HOST=imap.example.com
DOCFLOW_IMAP_USER=invoices@example.com
DOCFLOW_IMAP_PASSWORD=…
uv run docflow-email</pre></div>
  </div>`;
  $("#rev").onchange = (e) => localStorageSet("reviewer", e.target.value);
}

route();
