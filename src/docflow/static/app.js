/* Docflow UI — no build step, no framework. English and German. */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const app = $("#app");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const h = (strings, ...vals) => strings.reduce((a, s, i) => a + s + (i < vals.length ? vals[i] : ""), "");

// ------------------------------------------------------------------ language
function localStorageGet(k) { try { return localStorage.getItem(k); } catch { return null; } }
function localStorageSet(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }
let LANG = localStorageGet("lang") || ((navigator.language || "en").toLowerCase().startsWith("de") ? "de" : "en");
const LOC = () => (LANG === "de" ? "de-DE" : "en-GB");

// English text is the key; German is looked up. {x} placeholders are filled from `p`.
const DE = {
  "Inbox": "Eingang", "Review": "Prüfen", "Payments": "Zahlungen", "Dashboard": "Übersicht", "Master data": "Stammdaten",
  "Audit log": "Protokoll", "Settings": "Einstellungen",
  "Upload invoices, receipts, purchase orders or delivery notes: PDF, scans, phone photos or e-invoices (XRechnung, ZUGFeRD).":
    "Rechnungen, Belege, Bestellungen oder Lieferscheine hochladen: PDF, Scans, Handyfotos oder E-Rechnungen (XRechnung, ZUGFeRD).",
  "Load sample documents": "Beispieldokumente laden", "Drop files here or click to upload": "Dateien hier ablegen oder klicken",
  "Each file is read, checked and either approved or put in front of you.": "Jede Datei wird gelesen, geprüft und entweder freigegeben oder Ihnen vorgelegt.",
  "All": "Alle", "Needs review": "Zu prüfen", "Auto-approved": "Automatisch freigegeben", "Approved": "Freigegeben", "In progress": "In Arbeit",
  "Failed": "Fehlgeschlagen", "Rejected": "Abgelehnt", "Queued": "Wartet", "Processing": "Wird gelesen", "Search": "Suchen",
  "Document": "Dokument", "Status": "Status", "Vendor": "Lieferant", "Number": "Nummer", "Amount": "Betrag", "Note": "Hinweis", "Received": "Eingang",
  "No documents yet. Upload a file or load the samples.": "Noch keine Dokumente. Datei hochladen oder Beispiele laden.",
  "All checks passed": "Alle Prüfungen bestanden", "+{n} more": "+{n} weitere", "E-invoice": "E-Rechnung",
  "Uploading {n} file(s)…": "{n} Datei(en) werden hochgeladen…", "{n} queued": "{n} in Arbeit", "{n} duplicate(s) skipped": "{n} Duplikat(e) übersprungen",
  "{n} failed": "{n} fehlgeschlagen", "Generating {n} sample invoices…": "{n} Beispielrechnungen werden erzeugt…",
  "Review queue is empty": "Nichts zu prüfen", "Every document either went straight through or has been reviewed.": "Alle Dokumente wurden automatisch freigegeben oder bereits geprüft.",
  "Back to inbox": "Zum Eingang", "Document #{id} is being read…": "Dokument #{id} wird gelesen…",
  "Zoom out": "Verkleinern", "Fit": "Einpassen", "Zoom in": "Vergrößern", "Original": "Original",
  "What needs your attention": "Was Sie prüfen sollten", "Do not pay yet": "Noch nicht zahlen", "Please check": "Bitte prüfen",
  "Technical detail": "Technische Details", "Fields": "Felder", "Line items ({n})": "Positionen ({n})", "+ Add row": "+ Zeile",
  "remove row": "Zeile entfernen", "Checks": "Prüfungen", "{n} checks passed": "{n} Prüfungen bestanden", "show": "anzeigen", "hide": "ausblenden",
  "No rules for this document type.": "Keine Regeln für diesen Dokumenttyp.", "Details": "Details", "Model": "Modell", "Tokens in / out": "Tokens ein / aus",
  "Cost": "Kosten", "Processing time": "Verarbeitungszeit", "Payment QR": "Zahlungs-QR", "none found": "keiner gefunden", "Paid": "Bezahlt",
  "Corrections": "Korrekturen", "History": "Verlauf", "Approve": "Freigeben", "Reject": "Ablehnen", "Re-run": "Neu lesen", "Next": "Weiter",
  "next uncertain field": "nächstes unsicheres Feld", "Edit again": "Bearbeiten",
  "Went straight through: no one had to touch it.": "Automatisch freigegeben, ohne manuellen Eingriff.", "Reviewed by {r}": "Geprüft von {r}",
  "{n} correction(s)": "{n} Korrektur(en)", "Download XRechnung": "XRechnung herunterladen", "you changed this": "von Ihnen geändert", "edited": "geändert",
  "confidence": "Sicherheit", "critical field": "Pflichtfeld", "escalated ×{n}": "eskaliert ×{n}", "by {a}": "von {a}",
  "{n} check(s) still need attention. Press Approve again to approve anyway.": "{n} Prüfung(en) offen. Erneut auf Freigeben drücken, um trotzdem freizugeben.",
  "Approved #{id} in {s} s": "#{id} in {s} s freigegeben", "Rejected #{id}": "#{id} abgelehnt", "Re-running…": "Wird neu gelesen…", "Error": "Fehler",
  "Read from the e-invoice XML. No AI was needed.": "Aus dem E-Rechnungs-XML gelesen. Keine KI nötig.",
  "{n} documents processed in the last {d} days": "{n} Dokumente in den letzten {d} Tagen verarbeitet", "{d} days": "{d} Tage",
  "Straight-through rate": "Automatisierungsquote", "approved with no one touching them": "ohne manuellen Eingriff freigegeben",
  "Audited auto-approvals correct": "Stichproben korrekt", "{n} randomly audited": "{n} zufällig geprüft", "no audits yet": "noch keine Stichproben",
  "Cost per 1,000 documents": "Kosten pro 1.000 Dokumente", "{v} per document": "{v} pro Dokument", "Processing time p50": "Verarbeitungszeit (Median)",
  "Median review time": "Prüfzeit (Median)", "{n} documents reviewed": "{n} Dokumente geprüft", "Model spend this month": "Modellkosten diesen Monat",
  "of {v} budget": "von {v} Budget", "Documents per day": "Dokumente pro Tag", "Straight-through rate per day": "Automatisierungsquote pro Tag",
  "Accuracy per field": "Genauigkeit pro Feld", "share of reviewed documents where the field needed no correction": "Anteil geprüfter Dokumente ohne Korrektur des Feldes",
  "Review some documents to measure field accuracy.": "Prüfen Sie einige Dokumente, um die Genauigkeit zu messen.",
  "Why documents went to review": "Warum Dokumente geprüft werden mussten", "Model tiers used": "Genutzte Modellstufen", "Time saved": "Zeitersparnis",
  "Manual minutes per document": "Manuelle Minuten pro Dokument", "Hourly cost (€)": "Stundensatz (€)", "Hours saved": "Gesparte Stunden",
  "Labour value": "Wert der Arbeitszeit", "Model and infrastructure": "Modell und Infrastruktur", "Human review time": "Manuelle Prüfzeit",
  "Hours saved = documents × manual minutes − actual review minutes.": "Gesparte Stunden = Dokumente × manuelle Minuten − tatsächliche Prüfminuten.",
  "Documents by type": "Dokumente nach Typ", "No data yet.": "Noch keine Daten.", "No failed checks.": "Keine fehlgeschlagenen Prüfungen.",
  "Your ERP's vendor and purchase-order data. Invoices are checked against it: known vendor, bank account on file, open purchase order, amount within the order.":
    "Lieferanten- und Bestelldaten aus Ihrem ERP. Rechnungen werden dagegen geprüft: bekannter Lieferant, hinterlegtes Konto, offene Bestellung, Betrag im Rahmen.",
  "Vendors": "Lieferanten", "Vendor legal name": "Firmenname", "VAT ID": "USt-IdNr.", "IBAN on file": "Hinterlegte IBAN", "Add vendor": "Lieferant anlegen",
  "Blocked": "Gesperrt", "Active": "Aktiv", "Unblock": "Entsperren", "Block": "Sperren", "Delete": "Löschen",
  "Invoices from a blocked vendor, or paid to a blocked vendor's IBAN under any name, never go straight through.":
    "Rechnungen gesperrter Lieferanten oder an die IBAN eines gesperrten Lieferanten (unter beliebigem Namen) werden nie automatisch freigegeben.",
  "No vendors yet. Without vendor data, vendor and bank-account checks are skipped.": "Noch keine Lieferanten. Ohne Lieferantendaten entfallen Lieferanten- und Kontoprüfungen.",
  "Purchase orders": "Bestellungen", "PO number": "Bestellnummer", "Vendor name": "Lieferant", "Add PO": "Bestellung anlegen", "Open": "Offen", "Closed": "Geschlossen",
  "No purchase orders yet.": "Noch keine Bestellungen.",
  "Approved, unpaid invoices planned against the cash you have. Change an assumption and the plan updates.":
    "Freigegebene, offene Rechnungen, geplant gegen Ihre Liquidität. Ändern Sie eine Annahme, und der Plan passt sich an.",
  "Plan from": "Planen ab", "{c} cash": "Liquidität {c}", "Available today": "Heute verfügbar", "Expected inflows": "Erwartete Eingänge", "+ Add inflow": "+ Eingang",
  "None yet. Add confirmed incoming payments.": "Noch keine. Bestätigte Zahlungseingänge hinzufügen.", "amount": "Betrag", "remove": "entfernen",
  "No approved, unpaid invoices with a due date yet.": "Noch keine freigegebenen, offenen Rechnungen mit Fälligkeit.",
  "Not in the plan ({n})": "Nicht im Plan ({n})", "{a} short on {d}": "{a} fehlen am {d}", "{l} late, {u} unfunded.": "{l} verspätet, {u} nicht gedeckt.",
  "Find {a} by {d} to pay every invoice on time.": "{a} bis {d} beschaffen, um alle Rechnungen pünktlich zu zahlen.",
  "All {n} invoice(s) due in this period can be paid on time.": "Alle {n} fälligen Rechnung(en) in diesem Zeitraum können pünktlich bezahlt werden.",
  "{n} more fall due later.": "{n} weitere werden später fällig.", "Nothing falls due in the next {n} days.": "In den nächsten {n} Tagen wird nichts fällig.",
  "Due in this period": "Fällig im Zeitraum", "Pay today": "Heute zahlen", "Mark today's {n} payment(s) as paid": "{n} Zahlung(en) von heute als bezahlt markieren",
  "pay this supplier first": "diesen Lieferanten zuerst zahlen", "Invoice": "Rechnung", "Due": "Fällig", "Pay on": "Zahlen am", "On time": "Pünktlich",
  "Late": "Verspätet", "Unfunded": "Nicht gedeckt", "Later": "Später", "{n} days overdue": "{n} Tage überfällig",
  "Mark {n} invoice(s), {a}, as paid today? They leave the plan and are recorded in the audit log.":
    "{n} Rechnung(en) über {a} heute als bezahlt markieren? Sie verlassen den Plan und werden protokolliert.",
  "{n} payment(s) marked as paid": "{n} Zahlung(en) als bezahlt markiert",
  "Every document received, decision taken, correction made and payment marked, with who and when. Entries are never changed.":
    "Jeder Eingang, jede Entscheidung, Korrektur und Zahlung, mit wer und wann. Einträge werden nie verändert.",
  "Reviews": "Prüfungen", "Vendor changes": "Lieferantenänderungen", "Intake": "Eingang", "When": "Wann", "Event": "Ereignis", "By": "Von", "No events yet.": "Noch keine Ereignisse.",
  "How documents come in, how data reaches your ERP, and how the system learns.": "Wie Dokumente hereinkommen, wie Daten ins ERP gelangen und wie das System lernt.",
  "Your name": "Ihr Name", "shown on approvals": "erscheint bei Freigaben", "Language": "Sprache", "Pipeline": "Verarbeitung", "Provider": "Anbieter",
  "Model cascade": "Modellkaskade", "Auto-approve threshold": "Schwelle für automatische Freigabe", "Random QA sample": "Zufällige Stichprobe",
  "{p} of automatically approved documents": "{p} der automatisch freigegebenen Dokumente", "Budget this month": "Budget diesen Monat",
  "API access": "API-Zugang", "API key required": "API-Schlüssel erforderlich", "open: set DOCFLOW_API_KEY before going live": "offen: vor dem Livegang DOCFLOW_API_KEY setzen",
  "Grounding guard": "Abgleich mit der Seite", "on": "an", "off": "aus", "Get data into your ERP": "Daten ins ERP übernehmen",
  "Every approved document is sent to your webhook as signed JSON.": "Jedes freigegebene Dokument wird als signiertes JSON an Ihren Webhook gesendet.",
  "webhook configured": "Webhook eingerichtet", "no webhook": "kein Webhook", "Batch export": "Sammelexport", "Invoices CSV": "Rechnungen CSV",
  "Receipts CSV": "Belege CSV", "All approved (JSON)": "Alle freigegebenen (JSON)", "API documentation": "API-Dokumentation",
  "E-invoices": "E-Rechnungen", "XRechnung and ZUGFeRD / Factur-X are read straight from their XML: exact data, no AI, no cost. Approved invoices can be downloaded as XRechnung.":
    "XRechnung und ZUGFeRD / Factur-X werden direkt aus dem XML gelesen: exakte Daten, keine KI, keine Kosten. Freigegebene Rechnungen lassen sich als XRechnung herunterladen.",
  "Learning loop": "Lernschleife", "Every correction is stored as training data. Export it to fine-tune a smaller model; it is only used if it beats the current one.":
    "Jede Korrektur wird als Trainingsdatum gespeichert. Exportieren Sie sie zum Nachtrainieren eines kleineren Modells; es wird nur genutzt, wenn es besser ist.",
  "Download corrections (JSONL)": "Korrekturen herunterladen (JSONL)", "Email intake": "E-Mail-Eingang",
  "Point vendors (or a forwarding rule) at a dedicated mailbox. Attachments become documents.": "Lieferanten (oder eine Weiterleitung) an ein eigenes Postfach senden lassen. Anhänge werden zu Dokumenten.",
  "Settings come from DOCFLOW_* environment variables: see .env.example.": "Einstellungen kommen aus DOCFLOW_*-Umgebungsvariablen: siehe .env.example.",
  "This Docflow instance needs an API key:": "Diese Docflow-Instanz benötigt einen API-Schlüssel:",
  "Received_ev": "Eingegangen", "Processed": "Verarbeitet", "Sampled for QA": "Für Stichprobe gezogen", "Exported": "Exportiert", "Marked paid": "Als bezahlt markiert",
  "Payment mark removed": "Zahlungsmarkierung entfernt", "Deleted": "Gelöscht", "Vendor blocked": "Lieferant gesperrt", "Vendor unblocked": "Lieferant entsperrt",
  "due after the planning window": "fällig nach dem Planungszeitraum", "not enough cash in the planning window": "nicht genug Liquidität im Planungszeitraum",
  "overdue: pay now": "überfällig: jetzt zahlen", "{n} day(s) after due date": "{n} Tag(e) nach Fälligkeit",
  "no currency or positive total": "keine Währung oder kein positiver Betrag", "no due date: confirm the payment terms first": "kein Fälligkeitsdatum: zuerst Zahlungsbedingungen klären",
  "Take the tour": "Kurze Einführung", "Generating…": "Wird erzeugt…", "Drop to upload": "Loslassen zum Hochladen", "{n} could not be read": "{n} nicht lesbar",
  "Nothing matches this filter.": "Nichts entspricht diesem Filter.", "No documents yet.": "Noch keine Dokumente.",
  "Drop a file anywhere on this page, or load the samples to see Docflow at work.": "Datei irgendwo auf diese Seite ziehen oder Beispiele laden, um Docflow in Aktion zu sehen.",
  "Sample documents are ready": "Beispieldokumente sind bereit", "Waiting for you": "Wartet auf Sie", "Start reviewing →": "Jetzt prüfen →", "Nothing to review": "Nichts zu prüfen",
  "Do not pay": "Nicht zahlen", "possible fraud or manipulation": "möglicher Betrug oder Manipulation", "no fraud signals": "keine Betrugshinweise",
  "Due in the next 7 days": "Fällig in 7 Tagen", "+ {n} other currencies": "+ {n} weitere Währungen", "{n} invoice(s)": "{n} Rechnung(en)",
  "Processed automatically": "Automatisch verarbeitet", "{a} of {n} documents": "{a} von {n} Dokumenten", "All done": "Alles erledigt", "Plan payments": "Zahlungen planen",
  "Document not found": "Dokument nicht gefunden", "It may have been deleted, or the link is wrong.": "Es wurde evtl. gelöscht, oder der Link ist falsch.",
  "Seen on page {p}": "Gelesen auf Seite {p}", "Not found on the page: check this value against the document.": "Nicht auf der Seite gefunden: Wert mit dem Dokument vergleichen.",
  "Your day at a glance": "Ihr Tag auf einen Blick",
  "What is waiting for you, what must not be paid, what falls due this week, and how much went through on its own. Click any of them.":
    "Was auf Sie wartet, was nicht gezahlt werden darf, was diese Woche fällig wird und wie viel von selbst durchlief. Alles ist anklickbar.",
  "Drop documents in": "Dokumente hineinziehen",
  "PDFs, scans, phone photos or e-invoices (XRechnung, ZUGFeRD). You can drop files anywhere on the page.": "PDFs, Scans, Handyfotos oder E-Rechnungen (XRechnung, ZUGFeRD). Dateien können überall auf der Seite abgelegt werden.",
  "Everything in one list": "Alles in einer Liste", "Each document with its status and, if it needs you, the one thing to look at.": "Jedes Dokument mit Status und, falls nötig, dem einen Punkt, den Sie prüfen sollten.",
  "Plain-language reasons with the next step. Red means: do not pay until it is resolved.": "Verständliche Gründe mit dem nächsten Schritt. Rot heißt: nicht zahlen, bis es geklärt ist.",
  "Check a value at a glance": "Werte auf einen Blick prüfen",
  "Click a field: it lights up on the page, and a magnified crop shows exactly what was read.": "Feld anklicken: Es leuchtet auf der Seite auf, und ein vergrößerter Ausschnitt zeigt genau, was gelesen wurde.",
  "Decide": "Entscheiden", "Approve with Ctrl+Enter, or reject. Every decision and correction lands in the audit log.": "Mit Strg+Enter freigeben oder ablehnen. Jede Entscheidung und Korrektur landet im Protokoll.",
  "Pay on time": "Pünktlich zahlen",
  "Approved invoices planned against your cash: who gets paid when, and how much you would need to pay everyone on time.": "Freigegebene Rechnungen, geplant gegen Ihre Liquidität: wer wann bezahlt wird und wie viel nötig wäre, um alle pünktlich zu zahlen.",
  "Skip": "Überspringen", "Back": "Zurück", "Done": "Fertig", "You are all set.": "Sie sind startklar.",
  "New here? A one-minute tour shows how Docflow works.": "Neu hier? Eine einminütige Einführung zeigt, wie Docflow funktioniert.", "Not now": "Später",
  "Keyboard shortcuts": "Tastenkürzel", "Show or hide this help": "Diese Hilfe ein- oder ausblenden", "Go to inbox": "Zum Eingang",
  "Go to the next document to review": "Zum nächsten zu prüfenden Dokument", "Go to payments": "Zu den Zahlungen", "Approve (in review)": "Freigeben (beim Prüfen)",
  "Next uncertain field (in review)": "Nächstes unsicheres Feld (beim Prüfen)", "Close": "Schließen",
  "Swiss QR-bill": "Schweizer QR-Rechnung", "EPC GiroCode": "EPC-GiroCode", "Unknown": "Unbekannt",
};
const t = (s, p = {}) => (LANG === "de" && DE[s] ? DE[s] : s.replace(/_ev$/, "")).replace(/\{(\w+)\}/g, (_, k) => p[k] ?? "");
// server notes like "3 day(s) after due date"
const tNote = (s) => { if (!s) return ""; const m = String(s).match(/^(\d+) day\(s\) after due date$/); return m ? t("{n} day(s) after due date", { n: m[1] }) : t(s); };
const L = (o) => (o && typeof o === "object" ? (o[LANG] || o.en) : o);  // {en, de} from the server

const FIELD_DE = {
  vendor_name: "Lieferant", vendor_address: "Lieferantenadresse", vendor_vat_id: "USt-IdNr.", vendor_iban: "IBAN", payment_reference: "Zahlungsreferenz",
  customer_name: "Kunde", invoice_number: "Rechnungsnummer", invoice_date: "Rechnungsdatum", due_date: "Fälligkeitsdatum", po_number: "Bestellnummer",
  currency: "Währung", subtotal: "Nettobetrag", tax_amount: "MwSt.-Betrag", total: "Gesamtbetrag", date: "Datum", order_date: "Bestelldatum",
  delivery_date: "Lieferdatum", delivery_note_number: "Lieferscheinnummer", buyer_name: "Besteller", ship_to: "Lieferadresse", title: "Titel",
  summary: "Zusammenfassung", description: "Beschreibung", quantity: "Menge", unit_price: "Einzelpreis", vat_rate: "MwSt. %", amount: "Betrag", sku: "Artikelnr.",
};
const FIELD_EN = { vendor_vat_id: "VAT ID", vendor_iban: "IBAN", po_number: "PO number", tax_amount: "VAT amount", vat_rate: "VAT %", unit_price: "Unit price", quantity: "Qty" };
const label = (k) => { const leaf = String(k).replace(/\[\d+\]/g, "").split(".").pop();
  return LANG === "de" ? (FIELD_DE[leaf] || leaf.replace(/_/g, " ")) : (FIELD_EN[leaf] || leaf.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())); };
const TYPE = { invoice: ["Invoice", "Rechnung"], receipt: ["Receipt", "Beleg"], purchase_order: ["Purchase order", "Bestellung"],
  delivery_note: ["Delivery note", "Lieferschein"], other: ["Other", "Sonstiges"] };
const typeName = (k) => (TYPE[k] ? TYPE[k][LANG === "de" ? 1 : 0] : k || "");

// ------------------------------------------------------------------ formatting
function money(v, cur) {
  if (v == null || v === "") return "—";
  try { return new Intl.NumberFormat(LOC(), cur ? { style: "currency", currency: cur } : { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v); }
  catch { return new Intl.NumberFormat(LOC(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v) + (cur ? " " + cur : ""); }
}
const num = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat(LOC(), { maximumFractionDigits: d, minimumFractionDigits: d }).format(v));
const pct = (v, d = 1) => (v == null ? "—" : new Intl.NumberFormat(LOC(), { style: "percent", maximumFractionDigits: d, minimumFractionDigits: d }).format(v));
const usd = (v) => (v == null ? "—" : new Intl.NumberFormat(LOC(), { style: "currency", currency: "USD", maximumFractionDigits: v > 0 && v < 0.01 ? 5 : v < 10 ? 3 : 2 }).format(v));
const fmtDate = (iso) => (iso ? new Date(String(iso).length <= 10 ? iso + "T12:00:00" : iso).toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit", year: "numeric" }) : "—");
const fmtDateTime = (iso) => new Date(iso).toLocaleString(LOC(), { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const dayName = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(LOC(), { weekday: "short", day: "numeric", month: "short" });
function ago(iso) {
  if (!iso) return "";
  const s = (new Date(iso) - Date.now()) / 1000, rtf = new Intl.RelativeTimeFormat(LOC(), { numeric: "auto" });
  if (Math.abs(s) < 60) return rtf.format(0, "second");
  if (Math.abs(s) < 3600) return rtf.format(Math.round(s / 60), "minute");
  if (Math.abs(s) < 86400) return rtf.format(Math.round(s / 3600), "hour");
  return fmtDate(iso);
}

// ------------------------------------------------------------------ api, toast
async function api(path, opts = {}, retried = false) {
  const r = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}, ...opts,
    body: opts.body && !(opts.body instanceof FormData) ? JSON.stringify(opts.body) : opts.body });
  if (r.status === 401 && !retried) {
    // DOCFLOW_API_KEY is set on the server: ask once, keep it in a cookie so images and downloads work too
    const key = prompt(t("This Docflow instance needs an API key:"));
    if (key) { document.cookie = `docflow_key=${encodeURIComponent(key)}; path=/; SameSite=Strict`; return api(path, opts, true); }
  }
  if (!r.ok) { const e = new Error((await r.text()).slice(0, 300)); e.status = r.status; throw e; }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
function toast(msg, ms = 2600, kind = "") {
  const el = $("#toast"); el.textContent = msg; el.hidden = false; el.className = "toast " + kind;
  clearTimeout(toast._t); toast._t = setTimeout(() => (el.hidden = true), ms);
}

const STATUS = {
  queued: ["b-mute", "Queued"], processing: ["b-info spin", "Processing"], auto_approved: ["b-good", "Auto-approved"],
  needs_review: ["b-warn", "Needs review"], approved: ["b-good", "Approved"], rejected: ["b-mute", "Rejected"], failed: ["b-crit", "Failed"],
};
const badge = (s, audit) => { const [c, l] = STATUS[s] || ["b-mute", s]; return `<span class="badge ${c}">${t(l)}</span>` + (audit ? ` <span class="badge b-info">QA</span>` : ""); };
const eBadge = (e) => (e ? `<span class="badge b-info" title="${esc(e.format)}">${t("E-invoice")}</span>` : "");

let SCHEMAS = null, CONFIG = null;
async function schemas() { return SCHEMAS || (SCHEMAS = await api("/api/schemas")); }

let pollTimer = null;
function stopPoll() { clearTimeout(pollTimer); pollTimer = null; }

function renderChrome() {
  document.documentElement.lang = LANG;
  $$("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  $("#top-meta").innerHTML = `<button id="helpbtn" class="icon ghost" title="${t("Keyboard shortcuts")} (?)" aria-label="${t("Keyboard shortcuts")}">?</button><div class="lang" role="group" aria-label="${t("Language")}">` +
    ["de", "en"].map((l) => `<button data-lang="${l}" class="${l === LANG ? "on" : ""}" aria-pressed="${l === LANG}">${l.toUpperCase()}</button>`).join("") + "</div>";
  $("#helpbtn").onclick = () => showShortcuts();
  $$("[data-lang]").forEach((b) => (b.onclick = () => { LANG = b.dataset.lang; localStorageSet("lang", LANG); renderChrome(); route(); }));
}
async function refreshCounts() {
  try {
    const r = await api("/api/documents?status=needs_review&limit=1");
    const c = $("#review-count"); c.hidden = !r.total; c.textContent = r.total;
    CONFIG = CONFIG || await api("/api/config");
  } catch { /* ignore */ }
}

// ------------------------------------------------------------------ router
const routes = { inbox: viewInbox, review: viewReview, payments: viewPayments, dashboard: viewDashboard, pos: viewPOs, audit: viewAudit, settings: viewSettings };
async function route() {
  stopPoll(); document.onkeydown = null; window.onresize = null;
  const [name, arg] = (location.hash.replace(/^#\/?/, "") || "inbox").split("/");
  $$("nav a").forEach((a) => a.classList.toggle("active", a.dataset.nav === name));
  try { await (routes[name] || viewInbox)(arg); } catch (e) { app.innerHTML = `<div class="card empty">${t("Error")}: ${esc(e.message)}</div>`; }
  refreshCounts();
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ inbox
let inboxFilter = "", stopOnly = false, seeding = null;
async function viewInbox() {
  app.innerHTML = h`
    <div class="pagehead"><div><h1>${t("Inbox")}</h1>
      <p class="sub">${t("Upload invoices, receipts, purchase orders or delivery notes: PDF, scans, phone photos or e-invoices (XRechnung, ZUGFeRD).")}</p></div>
      <div class="row" style="gap:8px"><button id="tourbtn" class="ghost">${t("Take the tour")}</button><button id="seed">${t("Load sample documents")}</button></div></div>
    <div class="kpis" id="kpis"></div>
    <label class="drop" id="drop"><input type="file" id="file" multiple accept=".pdf,.xml,.png,.jpg,.jpeg,.tif,.tiff,.webp,.heic" hidden>
      <span class="drop-ico" aria-hidden="true">⇪</span>
      <strong>${t("Drop files here or click to upload")}</strong><span class="muted">${t("Each file is read, checked and either approved or put in front of you.")}</span></label>
    <div class="card listcard">
      <div class="row toolbar"><div class="chips" id="chips"></div><div class="spacer"></div>
        <input id="q" type="search" placeholder="${t("Search")}" aria-label="${t("Search")}"></div>
      <div id="list" class="tablewrap"></div></div>`;
  const filters = [["", "All"], ["needs_review", "Needs review"], ["auto_approved", "Auto-approved"], ["approved", "Approved"], ["queued,processing", "In progress"], ["failed", "Failed"], ["rejected", "Rejected"]];
  const renderChips = () => ($("#chips").innerHTML = filters.map(([v, l]) => `<button class="chip ${v === inboxFilter && !stopOnly ? "on" : ""}" data-v="${v}">${t(l)}</button>`).join("") +
    (stopOnly ? `<button class="chip on stop" data-v="stop">${t("Do not pay")} ✕</button>` : ""));
  renderChips();
  $("#chips").onclick = (e) => { const c = e.target.closest(".chip"); if (!c) return; stopOnly = false; inboxFilter = c.dataset.v === "stop" ? "" : c.dataset.v; renderChips(); loadList(); };
  const file = $("#file");
  file.onchange = () => { upload(file.files); file.value = ""; };  // reset, so picking the same file again still uploads
  $("#tourbtn").onclick = () => startTour();
  const seedBtn = $("#seed");
  const seedBusy = () => { seedBtn.disabled = true; seedBtn.innerHTML = `<span class="spinner"></span> ${t("Generating…")}`; };
  if (seeding) seedBusy();
  seedBtn.onclick = async () => {
    seedBusy();
    const before = (await api("/api/documents?limit=1")).total;
    await api("/api/demo/seed?n=8", { method: "POST" });
    seeding = { before, n: 8, until: Date.now() + 120000 };
    toast(t("Generating {n} sample invoices…", { n: 8 }));
    loadList();
  };
  let qt; $("#q").oninput = () => { clearTimeout(qt); qt = setTimeout(loadList, 250); };
  await loadList();
  maybeOfferTour();
}
async function upload(files) {
  files = [...files];
  if (!files.length) return;
  const fd = new FormData(); files.forEach((f) => fd.append("files", f));
  toast(t("Uploading {n} file(s)…", { n: files.length }), 20000);
  let res;
  try { res = await api("/api/documents", { method: "POST", body: fd }); } catch (e) { toast(t("Error") + ": " + e.message, 6000, "err"); return; }
  const bad = res.filter((r) => r.status === "error"), dup = res.filter((r) => r.status === "duplicate");
  const ok = res.length - bad.length - dup.length;
  toast([ok ? t("{n} queued", { n: ok }) : "", dup.length ? t("{n} duplicate(s) skipped", { n: dup.length }) : "",
    bad.length ? t("{n} could not be read", { n: bad.length }) + ` (${bad.map((b) => b.filename).join(", ")})` : ""].filter(Boolean).join(" · "),
    bad.length ? 7000 : 4500, bad.length ? "err" : "ok");
  if (!$("#list")) location.hash = "#/inbox"; else loadList();
}
// drag files anywhere onto the window
function initGlobalDrop() {
  const ov = document.createElement("div"); ov.id = "dropall"; ov.hidden = true;
  document.body.appendChild(ov);
  let depth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth++; ov.textContent = t("Drop to upload"); ov.hidden = false; });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; ov.hidden = true; } });
  window.addEventListener("drop", (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth = 0; ov.hidden = true; upload(e.dataTransfer.files); });
}
function whyCell(d) {
  if (d.status === "auto_approved" || d.status === "approved") return `<span class="muted">${t("All checks passed")}</span>`;
  if (d.status === "queued" || d.status === "processing") return `<span class="progress" aria-label="${t("Processing")}"><i></i></span>`;
  if (!d.why) return "";
  return `<span class="why ${d.why.severity}"><i></i>${esc(L(d.why.title))}</span>${d.why.more ? ` <span class="muted">${t("+{n} more", { n: d.why.more })}</span>` : ""}`;
}
function renderKpis(all) {
  const el = $("#kpis"); if (!el) return;
  const waiting = all.filter((d) => d.status === "needs_review");
  const stops = waiting.filter((d) => d.why?.severity === "stop");
  const done = all.filter((d) => !["queued", "processing", "failed"].includes(d.status));
  const auto = done.filter((d) => d.status === "auto_approved");
  const horizon = new Date(Date.now() + 7 * 864e5).toISOString().slice(0, 10);
  const due = all.filter((d) => ["approved", "auto_approved"].includes(d.status) && !d.paid_at && d.due_date && d.due_date <= horizon && d.total > 0);
  const sums = {}; due.forEach((d) => (sums[d.currency || "EUR"] = (sums[d.currency || "EUR"] || 0) + d.total));
  const cur = Object.keys(sums).sort((a, b) => sums[b] - sums[a]);
  const kpi = (cls, go, v, k, d) => `<button class="kpi ${cls}" data-go="${go}"><span class="v">${v}</span><span class="k">${k}</span><span class="d">${d}</span></button>`;
  el.innerHTML = kpi(waiting.length ? "warn" : "good", "review", num(waiting.length), t("Waiting for you"), waiting.length ? t("Start reviewing →") : t("Nothing to review"))
    + kpi(stops.length ? "crit" : "", "stop", num(stops.length), t("Do not pay"), stops.length ? t("possible fraud or manipulation") : t("no fraud signals"))
    + kpi("", "payments", cur.length ? money(sums[cur[0]], cur[0]) : "—", t("Due in the next 7 days"), cur.length > 1 ? t("+ {n} other currencies", { n: cur.length - 1 }) : t("{n} invoice(s)", { n: due.length }))
    + kpi("", "auto", done.length ? pct(auto.length / done.length, 0) : "—", t("Processed automatically"), t("{a} of {n} documents", { a: auto.length, n: done.length }));
  $$("[data-go]", el).forEach((b) => (b.onclick = () => {
    const g = b.dataset.go;
    if (g === "review") location.hash = "#/review";
    else if (g === "payments") location.hash = "#/payments";
    else { stopOnly = g === "stop"; inboxFilter = g === "auto" ? "auto_approved" : g === "stop" ? "needs_review" : ""; viewInbox(); }
  }));
}
async function loadList() {
  if (!$("#list")) return;
  const q = $("#q")?.value || "";
  const [r, all] = await Promise.all([
    api(`/api/documents?limit=200${inboxFilter ? "&status=" + inboxFilter : ""}${q ? "&q=" + encodeURIComponent(q) : ""}`),
    api("/api/documents?limit=200")]);
  if (!$("#list")) return;  // navigated away meanwhile
  renderKpis(all.items);
  const items = stopOnly ? r.items.filter((d) => d.why?.severity === "stop") : r.items;
  $("#list").innerHTML = !items.length ? (q || inboxFilter || stopOnly ? `<div class="empty">${t("Nothing matches this filter.")}</div>`
    : `<div class="empty"><div class="empty-ico" aria-hidden="true">✉</div><b>${t("No documents yet.")}</b><br>${t("Drop a file anywhere on this page, or load the samples to see Docflow at work.")}</div>`) : h`
    <table class="inbox"><thead><tr><th>${t("Document")}</th><th>${t("Status")}</th><th>${t("Vendor")}</th><th class="num">${t("Amount")}</th><th>${t("Note")}</th><th>${t("Received")}</th></tr></thead>
    <tbody>${items.map((d) => h`<tr class="click ${d.status === "processing" || d.status === "queued" ? "busy" : ""}" data-id="${d.id}" tabindex="0">
      <td><div class="truncate doc">${esc(d.filename)}</div><div class="muted small">${esc(typeName(d.doc_type))}${d.number ? " · " + esc(d.number) : ""} ${eBadge(d.einvoice)}</div></td>
      <td>${badge(d.status, d.audit)}</td>
      <td class="truncate" style="max-width:220px">${esc(d.vendor || "")}</td>
      <td class="num">${d.total != null ? money(d.total, d.currency) : ""}</td>
      <td class="truncate" style="max-width:320px">${whyCell(d)}</td>
      <td class="muted nowrap">${ago(d.created_at)}</td></tr>`).join("")}</tbody></table>`;
  $$("#list tr[data-id]").forEach((tr) => { tr.onclick = () => (location.hash = "#/review/" + tr.dataset.id);
    tr.onkeydown = (e) => { if (e.key === "Enter") tr.onclick(); }; });
  const busy = all.items.some((d) => d.status === "queued" || d.status === "processing");
  if (seeding && (all.total >= seeding.before + seeding.n && !busy || Date.now() > seeding.until)) {
    seeding = null; const b = $("#seed"); if (b) { b.disabled = false; b.textContent = t("Load sample documents"); }
    toast(t("Sample documents are ready"), 3000, "ok");
  }
  if (busy || seeding) { stopPoll(); pollTimer = setTimeout(() => { loadList(); refreshCounts(); }, 1500); }
}

// ------------------------------------------------------------------ review
const R = {};  // review state
async function viewReview(id) {
  if (!id) {
    const n = await api("/api/review/next");
    if (n.id) { location.replace("#/review/" + n.id); return; }
    app.innerHTML = `<div class="card empty done"><div class="done-ico" aria-hidden="true">✓</div><h2>${t("All done")}</h2><p>${t("Every document either went straight through or has been reviewed.")}</p>
      <div class="row" style="justify-content:center;gap:8px"><a class="btn" href="#/inbox">${t("Back to inbox")}</a><a class="btn" href="#/payments">${t("Plan payments")}</a></div></div>`;
    return;
  }
  let doc, sc;
  try { [doc, sc] = await Promise.all([api("/api/documents/" + id), schemas()]); }
  catch (e) {
    if (e.status !== 404) throw e;
    app.innerHTML = `<div class="card empty"><h2>${t("Document not found")}</h2><p>${t("It may have been deleted, or the link is wrong.")}</p><a class="btn" href="#/inbox">${t("Back to inbox")}</a></div>`;
    return;
  }
  if (doc.status === "queued" || doc.status === "processing") {
    app.innerHTML = `<div class="card empty"><span class="badge b-info spin">${t("Processing")}</span><p>${t("Document #{id} is being read…", { id: doc.id })}</p></div>`;
    pollTimer = setTimeout(() => viewReview(id), 1500); return;
  }
  Object.assign(R, { doc, sc, page: 0, zoom: 1, active: null, t0: performance.now(), warned: false,
    type: doc.doc_type || "other", form: structuredClone(doc.final || doc.extracted || {}), checks: doc.validation || [] });
  R.readonly = ["approved", "auto_approved", "rejected"].includes(doc.status);
  const canX = doc.doc_type === "invoice" && ["approved", "auto_approved"].includes(doc.status);
  app.innerHTML = h`
    <div class="review">
      <div class="card viewer">
        <div class="viewer-bar">
          <a href="#/inbox" class="btn icon" aria-label="${t("Back to inbox")}">←</a>
          <b class="truncate" style="max-width:340px">${esc(doc.filename)}</b>
          <span id="pages"></span><div class="spacer"></div>
          <button id="zo" class="icon" title="${t("Zoom out")}" aria-label="${t("Zoom out")}">−</button><button id="zf">${t("Fit")}</button><button id="zi" class="icon" title="${t("Zoom in")}" aria-label="${t("Zoom in")}">+</button>
          <a class="btn" href="/api/documents/${doc.id}/original" target="_blank">${t("Original")}</a>
        </div>
        <div class="canvas" id="canvas"><div class="pagewrap" id="pagewrap"><img id="pageimg" alt="page"><svg id="overlay" viewBox="0 0 1 1" preserveAspectRatio="none"></svg></div></div>
      </div>
      <div class="card panel">
        <div class="panel-head">
          <div class="row" style="gap:10px"><span class="muted">#${doc.id}</span>${badge(doc.status, doc.audit)} ${eBadge(doc.einvoice)}<div class="spacer"></div>
            <select id="dtype" style="width:auto" ${R.readonly ? "disabled" : ""} aria-label="${t("Document")}">${sc.types.map((x) => `<option value="${x}" ${x === R.type ? "selected" : ""}>${esc(typeName(x))}</option>`).join("")}</select></div>
          ${R.readonly ? `<div class="note quiet">${doc.status === "auto_approved" ? t("Went straight through: no one had to touch it.") : t("Reviewed by {r}", { r: esc(doc.reviewer || "—") })}${doc.corrections?.length ? " · " + t("{n} correction(s)", { n: doc.corrections.length }) : ""}</div>` : ""}
          ${doc.einvoice ? `<div class="note">${t("Read from the e-invoice XML. No AI was needed.")} <span class="muted">${esc(doc.einvoice.format)}</span></div>` : ""}
        </div>
        <div class="panel-body" id="pbody"></div>
        <div class="panel-foot">
          ${R.readonly ? `${canX ? `<a class="btn" href="/api/documents/${doc.id}/xrechnung.xml">${t("Download XRechnung")}</a>` : ""}<button id="reopen">${t("Edit again")}</button><div class="spacer"></div>` :
            `<button class="primary" id="approve">${t("Approve")} <kbd>Ctrl ↵</kbd></button><button id="reject" class="danger">${t("Reject")}</button><div class="spacer"></div>`}
          <button id="reproc">${t("Re-run")}</button>
          ${doc.next_review_id ? `<a class="btn" href="#/review/${doc.next_review_id}">${t("Next")} →</a>` : ""}
        </div>
      </div>
    </div>`;
  $("#pages").innerHTML = doc.pages > 1 ? Array.from({ length: doc.pages }, (_, i) => `<button data-p="${i}" class="icon">${i + 1}</button>`).join(" ") : "";
  $("#pages").onclick = (e) => { const b = e.target.closest("[data-p]"); if (b) showPage(+b.dataset.p); };
  $("#zi").onclick = () => setZoom(R.zoom * 1.25); $("#zo").onclick = () => setZoom(R.zoom / 1.25); $("#zf").onclick = () => setZoom(1);
  $("#dtype").onchange = (e) => { R.type = e.target.value; R.form = remap(R.form, R.type); renderForm(); revalidate(); };
  $("#reproc").onclick = async () => { await api(`/api/documents/${doc.id}/reprocess`, { method: "POST" }); toast(t("Re-running…")); viewReview(doc.id); };
  if (R.readonly) $("#reopen").onclick = () => { R.readonly = false; doc.status = "needs_review"; viewReviewEditable(); };
  else bindReviewActions();
  showPage(0); renderForm();
  window.onresize = () => setZoom(R.zoom);
  if (!R.readonly) setTimeout(() => focusNextUncertain(true), 50);
}
function viewReviewEditable() {
  $(".panel-foot").innerHTML = `<button class="primary" id="approve">${t("Approve")} <kbd>Ctrl ↵</kbd></button><button id="reject" class="danger">${t("Reject")}</button><div class="spacer"></div>`;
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
  $("#pagewrap").style.width = (cv.clientWidth - 32) * R.zoom + "px";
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
    return `<rect class="box ${conf[path] < thr ? "low" : ""} ${path === R.active ? "active" : ""}" data-path="${esc(path)}" x="${x0 - pad}" y="${y0 - pad}" width="${x1 - x0 + 2 * pad}" height="${y1 - y0 + 2 * pad}" rx="0.003"><title>${esc(label(path))}</title></rect>`;
  }).join("");
  $$("#overlay .box").forEach((r) => (r.onclick = () => { const inp = $(`input[data-path="${CSS.escape(r.dataset.path)}"]`, $("#pbody")); if (inp) inp.focus(); }));
}
// "Seen on page": a magnified crop of where the focused value sits on the document
function showEvidence(path) {
  $("#evidence")?.remove();
  const b = (R.doc.field_boxes || {})[path], row = path && $(`input[data-path="${CSS.escape(path)}"]`, $("#pbody"))?.closest(".field");
  const size = (R.doc.page_sizes || [])[b?.page];
  if (row && !b && (R.doc.field_boxes && Object.keys(R.doc.field_boxes).length) && getPath(R.form, path) != null && getPath(R.form, path) !== "") {
    const ev = document.createElement("div"); ev.id = "evidence"; ev.className = "evidence missing";
    ev.textContent = t("Not found on the page: check this value against the document.");
    row.insertAdjacentElement("afterend", ev); return;
  }
  if (!b || !row || !size) return;
  const [x0, y0, x1, y1] = b.bbox;
  // show the value with some context, at most at the page image's own resolution (never blown up)
  const indent = innerWidth > 760 ? 156 : 0;  // lines up with the inputs (see .evidence in styles.css)
  const maxW = Math.min(row.clientWidth - indent - 8, 460), bgW = Math.min(size[0] * 1.1, maxW / Math.max(0.12, x1 - x0 + 0.06));
  const bgH = bgW * size[1] / size[0], W = Math.min(maxW, bgW), H = Math.min(80, Math.max(34, (y1 - y0) * bgH + 22));
  const cxm = ((x0 + x1) / 2) * bgW, cym = ((y0 + y1) / 2) * bgH;
  const cx0 = Math.max(0, Math.min(bgW - W, cxm - W / 2)) / bgW, cy0 = Math.max(0, Math.min(bgH - H, cym - H / 2)) / bgH;
  const ev = document.createElement("div"); ev.id = "evidence"; ev.className = "evidence";
  ev.innerHTML = `<div class="ev-img" style="width:${W}px;height:${H}px;background-image:url('/api/documents/${R.doc.id}/pages/${b.page}');background-size:${bgW}px ${bgH}px;background-position:${-cx0 * bgW}px ${-cy0 * bgH}px">
    <i style="left:${(x0 - cx0) * bgW - 3}px;top:${(y0 - cy0) * bgH - 3}px;width:${(x1 - x0) * bgW + 6}px;height:${(y1 - y0) * bgH + 6}px"></i></div>
    <span class="ev-cap">${t("Seen on page {p}", { p: b.page + 1 })}</span>`;
  row.insertAdjacentElement("afterend", ev);
}
function setActive(path) {
  R.active = path;
  showEvidence(path);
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
const norm = (v) => (v == null || v === "" ? null : typeof v === "number" ? Math.round(v * 100) / 100 : String(v).trim());
function confCell(path) {
  const orig = getPath(R.doc.extracted || {}, path), cur = getPath(R.form, path);
  if (R.doc.extracted && norm(orig) !== norm(cur)) return `<span class="conf c-mid" title="${t("you changed this")}">${t("edited")}</span>`;
  const c = (R.doc.field_confidence || {})[path]; if (c == null || cur == null || cur === "") return `<span class="conf muted"></span>`;
  const thr = CONFIG?.auto_approve_threshold ?? 0.9, cls = c >= thr ? "c-hi" : c >= 0.6 ? "c-mid" : "c-lo";
  const col = c >= thr ? "var(--good)" : c >= 0.6 ? "var(--warning)" : "var(--critical)";
  return `<span class="conf ${cls}" title="${t("confidence")} ${Math.round(c * 100)}%"><span class="bar"><i style="width:${c * 100}%;background:${col}"></i></span></span>`;
}
// fields whose value is shown in the locale's number format but edited as typed
const isDateField = (k) => /(^|_)date$/.test(String(k).split(".").pop());
const showDate = (v) => (v && LANG === "de" && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v.split("-").reverse().join(".") : v ?? "");
function parseDate(s) {  // accepts 17.08.2026, 17.8.26 or ISO; stores ISO
  const m = String(s).trim().match(/^(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})$/);
  if (!m) return s.trim() === "" ? null : s.trim();
  const y = m[3].length === 2 ? "20" + m[3] : m[3];
  return `${y}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
}
const showNum = (v) => (v == null || v === "" ? "" : typeof v === "number" ? v.toLocaleString(LOC(), { maximumFractionDigits: 4 }) : v);

function attentionHtml() {
  const items = R.doc.attention || [];
  if (!items.length || R.readonly) return "";
  const stop = items.some((i) => i.severity === "stop");
  return `<section class="attention ${stop ? "stop" : ""}" aria-label="${t("What needs your attention")}">
    <h3>${stop ? t("Do not pay yet") : t("What needs your attention")}</h3>
    <ol>${items.map((i, n) => `<li class="${i.severity}" data-fields="${esc((i.fields || []).join(","))}" tabindex="0">
      <div class="at-title">${esc(L(i.title))}</div><div class="at-action">${esc(L(i.action))}</div>
      ${i.detail ? `<details><summary>${t("Technical detail")}</summary><div class="mono small">${esc(i.detail)}</div></details>` : ""}</li>`).join("")}</ol></section>`;
}
function renderForm() {
  const s = R.sc.schemas[R.type], crit = new Set(s.critical), ro = R.readonly ? "readonly" : "";
  const errFields = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
  let html = attentionHtml() + `<div class="section-title">${t("Fields")}</div>`;
  for (const k of s.order) {
    const f = s.fields[k];
    if (f.kind === "list") continue;
    const v = R.form[k];
    html += `<div class="field ${errFields.has(k) ? "err" : ""} ${R.doc.extracted && norm(getPath(R.doc.extracted, k)) !== norm(v) ? "changed" : ""}">
      <label for="f-${k}" title="${esc(f.description || "")}">${esc(label(k))}${crit.has(k) ? `<span class="crit" title="${t("critical field")}">*</span>` : ""}</label>
      <input id="f-${k}" data-path="${k}" data-kind="${isDateField(k) ? "date" : f.kind}" value="${esc(f.kind === "number" ? showNum(v) : isDateField(k) ? showDate(v) : v ?? "")}" ${ro} placeholder="${isDateField(k) && LANG === "de" ? "TT.MM.JJJJ" : "—"}" class="${f.kind === "number" ? "num" : ""}">
      <span data-conf="${k}">${confCell(k)}</span></div>`;
  }
  if (s.fields.line_items) {
    const cols = s.fields.line_items.columns, items = R.form.line_items || [];
    html += `<div class="section-title">${t("Line items ({n})", { n: items.length })}</div><table class="lines"><thead><tr><th></th>${cols.map((c) => `<th class="${c === "description" ? "" : "num"}">${esc(label(c))}</th>`).join("")}<th></th></tr></thead><tbody>
      ${items.map((li, i) => `<tr>${(() => { const ps = cols.map((c) => `line_items[${i}].${c}`); const cs = ps.map((p) => (R.doc.field_confidence || {})[p]).filter((x) => x != null); const m = cs.length ? Math.min(...cs) : null;
        const thr = CONFIG?.auto_approve_threshold ?? 0.9; return `<td class="cf"><i style="background:${m == null ? "var(--grid)" : m >= thr ? "var(--good)" : m >= 0.6 ? "var(--warning)" : "var(--critical)"}"></i></td>`; })()}
        ${cols.map((c) => { const p = `line_items[${i}].${c}`, isNum = !(c === "description" || c === "sku");
          return `<td style="${c === "description" ? "width:42%" : ""}"><input data-path="${p}" data-kind="${isNum ? "number" : "text"}" class="${isNum ? "num" : ""} ${errFields.has(p) ? "err" : ""}" value="${esc(isNum ? showNum(li[c]) : li[c] ?? "")}" ${ro} aria-label="${esc(label(c))}"></td>`; }).join("")}
        <td>${R.readonly ? "" : `<button class="xbtn" data-del="${i}" title="${t("remove row")}" aria-label="${t("remove row")}">✕</button>`}</td></tr>`).join("")}
      </tbody></table>${R.readonly ? "" : `<button id="addrow" class="small-btn">${t("+ Add row")}</button>`}`;
  }
  html += `<div class="section-title">${t("Checks")}</div><ul class="checks" id="checks"></ul>
    <details class="more"><summary>${t("Details")}</summary><div class="kv small">
    <div>${t("Model")}</div><div class="mono">${esc(R.doc.model || "—")}${R.doc.tiers_tried > 1 ? ` <span class="badge b-info">${t("escalated ×{n}", { n: R.doc.tiers_tried - 1 })}</span>` : ""}</div>
    <div>${t("Tokens in / out")}</div><div>${num(R.doc.tokens_in)} / ${num(R.doc.tokens_out)}</div>
    <div>${t("Cost")}</div><div>${usd(R.doc.cost_usd)}</div><div>${t("Processing time")}</div><div>${num((R.doc.latency_ms || 0) / 1000, 1)} s</div>
    <div>${t("Payment QR")}</div><div>${qrLine(R.doc.payment_qr)}</div>
    ${R.doc.paid_at ? `<div>${t("Paid")}</div><div>${fmtDate(R.doc.paid_at)}</div>` : ""}
    ${R.doc.corrections?.length ? `<div>${t("Corrections")}</div><div>${R.doc.corrections.map((c) => `<div><span class="muted">${esc(label(c.field))}:</span> ${esc(c.from ?? "∅")} → <b>${esc(c.to ?? "∅")}</b></div>`).join("")}</div>` : ""}</div>
    ${R.doc.events?.length ? `<div class="section-title">${t("History")}</div><ol class="timeline">${R.doc.events.map(eventItem).join("")}</ol>` : ""}</details>`;
  $("#pbody").innerHTML = html;
  renderChecks();
  $$("#pbody .attention li[data-fields]").forEach((li) => { const go = () => { const f = li.dataset.fields.split(",")[0]; const inp = f ? $(`input[data-path="${CSS.escape(f)}"]`, $("#pbody")) : null; inp?.focus(); };
    li.onclick = (e) => { if (!e.target.closest("details")) go(); }; li.onkeydown = (e) => { if (e.key === "Enter") go(); }; });
  $$("#pbody [data-path]").forEach((inp) => {
    inp.onfocus = () => setActive(inp.dataset.path);
    inp.oninput = () => {
      const v = inp.dataset.kind === "number" ? parseNum(inp.value) : inp.dataset.kind === "date" ? parseDate(inp.value) : (inp.value.trim() === "" ? null : inp.value);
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
  if (!q) return `<span class="muted">${t("none found")}</span>`;
  return `${t(q.format === "swiss_qr" ? "Swiss QR-bill" : "EPC GiroCode")} · <span class="mono">${esc(q.iban || "")}</span>${q.amount != null ? ` · ${money(q.amount, q.currency)}` : ""}`;
}
const ACTION_LABEL = { received: "Received_ev", processed: "Processed", failed: "Failed", qa_audit: "Sampled for QA", approved: "Approved", rejected: "Rejected",
  exported: "Exported", paid: "Marked paid", unpaid: "Payment mark removed", reprocess: "Re-run", deleted: "Deleted",
  vendor_blocked: "Vendor blocked", vendor_unblocked: "Vendor unblocked" };
const actionLabel = (a) => (ACTION_LABEL[a] ? t(ACTION_LABEL[a]) : a);
function eventItem(e) {
  return `<li><span class="t muted">${esc(fmtDateTime(e.at))}</span><b>${esc(actionLabel(e.action))}</b>` +
    `${e.actor && e.actor !== "system" ? ` <span class="muted">${t("by {a}", { a: esc(e.actor) })}</span>` : ""}${e.detail ? `<div class="d">${esc(e.detail)}</div>` : ""}</li>`;
}
function renderChecks() {
  const ok = R.checks.filter((c) => c.passed), open = R.checks.filter((c) => !c.passed);
  const item = (c) => `<li class="${c.passed ? "" : c.severity === "error" ? "fail" : "warn"}" data-fields="${esc(c.fields.join(","))}">
    <span class="ico ${c.passed ? "ok" : c.severity === "error" ? "fail" : "warn"}" aria-hidden="true">${c.passed ? "✓" : "!"}</span><span>${esc(c.message)}</span></li>`;
  $("#checks").innerHTML = !R.checks.length ? `<li class="muted">${t("No rules for this document type.")}</li>` :
    open.map(item).join("") + (ok.length ? `<li class="okline"><span class="ico ok" aria-hidden="true">✓</span><span>${t("{n} checks passed", { n: ok.length })} · <a href="#" id="showok">${R.showOk ? t("hide") : t("show")}</a></span></li>` +
      `<div id="oklist" ${R.showOk ? "" : "hidden"}>${ok.map(item).join("")}</div>` : "");
  const so = $("#showok"); if (so) so.onclick = (e) => { e.preventDefault(); R.showOk = !R.showOk; renderChecks(); };
  $$("#checks li[data-fields]").forEach((li) => (li.onclick = () => { const f = li.dataset.fields.split(",")[0]; $(`input[data-path="${CSS.escape(f)}"]`, $("#pbody"))?.focus(); }));
}
async function revalidate() {
  try {
    const r = await api(`/api/documents/${R.doc.id}/validate`, { method: "POST", body: { doc_type: R.type, data: R.form } });
    R.checks = r.validation; renderChecks();
    const err = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
    $$("#pbody [data-path]").forEach((inp) => { const f = inp.closest(".field"); (f || inp).classList.toggle("err", err.has(inp.dataset.path)); });
  } catch { /* ignore transient */ }
}
function focusNextUncertain(initial) {
  const thr = CONFIG?.auto_approve_threshold ?? 0.9, conf = R.doc.field_confidence || {};
  const err = new Set(R.checks.filter((c) => !c.passed && c.severity === "error").flatMap((c) => c.fields));
  const inputs = $$("#pbody [data-path]");
  const cur = inputs.findIndex((i) => i.dataset.path === R.active);
  const crit = new Set([...(R.sc.schemas[R.type].critical || []), "vendor_iban", "po_number"]);
  const bad = (i) => err.has(i.dataset.path) || ((conf[i.dataset.path] ?? 1) < thr && (i.value !== "" || crit.has(i.dataset.path)));
  const next = inputs.slice(cur + 1).find(bad) || inputs.find(bad);
  // on opening, keep the attention list in view: highlight the field without scrolling to it
  if (next) { next.focus({ preventScroll: !!initial }); next.select?.(); }
}
async function submitReview(action) {
  if (R.busy) return; R.busy = true;
  try {
    const failing = R.checks.filter((c) => !c.passed && c.severity === "error");
    if (action === "approve" && failing.length && !R.warned) { R.warned = true; toast(t("{n} check(s) still need attention. Press Approve again to approve anyway.", { n: failing.length }), 4000); return; }
    await api(`/api/documents/${R.doc.id}/review`, { method: "POST", body: { action, doc_type: R.type, data: R.form, reviewer: localStorageGet("reviewer") || "reviewer", seconds: (performance.now() - R.t0) / 1000 } });
    toast(action === "approve" ? t("Approved #{id} in {s} s", { id: R.doc.id, s: ((performance.now() - R.t0) / 1000).toFixed(0) }) : t("Rejected #{id}", { id: R.doc.id }));
    const n = await api("/api/review/next");
    location.hash = n.id ? "#/review/" + n.id : "#/inbox";
  } catch (e) { toast(t("Error") + ": " + e.message, 5000); } finally { R.busy = false; }
}

// ------------------------------------------------------------------ dashboard
let dashDays = 30;
async function viewDashboard() {
  const m = await api("/api/metrics?days=" + dashDays);
  const manualMin = Number(localStorageGet("manualMin") || 4), rate = Number(localStorageGet("hourlyRate") || 35);
  const savedH = Math.max(0, m.processed * manualMin / 60 - m.review_seconds.total_minutes / 60);
  const budgetPct = m.cost.monthly_budget ? m.cost.month_spend / m.cost.monthly_budget : 0;
  app.innerHTML = h`
    <div class="pagehead"><div><h1>${t("Dashboard")}</h1><p class="sub">${t("{n} documents processed in the last {d} days", { n: num(m.processed), d: m.window_days })}</p></div>
      <div class="chips" id="range">${[7, 30, 90].map((d) => `<button class="chip ${d === dashDays ? "on" : ""}" data-d="${d}">${t("{d} days", { d })}</button>`).join("")}</div></div>
    <div class="grid tiles">
      ${tile(t("Straight-through rate"), pct(m.stp_rate), t("approved with no one touching them"))}
      ${tile(t("Audited auto-approvals correct"), m.audit_clean_rate == null ? "—" : pct(m.audit_clean_rate), m.audited ? t("{n} randomly audited", { n: m.audited }) : t("no audits yet"))}
      ${tile(t("Median review time"), m.review_seconds.p50 == null ? "—" : num(m.review_seconds.p50) + " s", t("{n} documents reviewed", { n: m.reviewed_docs }))}
      ${tile(t("Processing time p50"), m.latency_ms.p50 == null ? "—" : num(m.latency_ms.p50 / 1000, 1) + " s", "")}
      <div class="card tile"><div class="k">${t("Model spend this month")}</div><div class="v">${usd(m.cost.month_spend)}</div><div class="d">${t("of {v} budget", { v: usd(m.cost.monthly_budget) })}</div><div class="meter"><i style="width:${Math.min(100, budgetPct * 100)}%;background:${budgetPct > 0.9 ? "var(--critical)" : budgetPct > 0.7 ? "var(--warning)" : "var(--series-1)"}"></i></div></div>
    </div>
    <div class="grid charts">
      <div class="card chart"><h2>${t("Documents per day")}</h2><div id="c-vol"></div></div>
      <div class="card"><h2>${t("Why documents went to review")}</h2><div id="c-checks"></div></div>
      <div class="card chart"><h2>${t("Straight-through rate per day")}</h2><div id="c-stp"></div></div>
      <div class="card"><h2>${t("Accuracy per field")}</h2><p class="muted small" style="margin-top:-6px">${t("share of reviewed documents where the field needed no correction")}</p><div id="c-acc"></div></div>
      <div class="card"><h2>${t("Time saved")}</h2>
        <div class="row" style="gap:12px;margin-bottom:12px;flex-wrap:wrap"><label class="inl">${t("Manual minutes per document")} <input id="mm" type="number" value="${manualMin}"></label>
          <label class="inl">${t("Hourly cost (€)")} <input id="hr" type="number" value="${rate}"></label></div>
        <div class="kv"><div>${t("Hours saved")}</div><div><b>${num(savedH, 1)} h</b></div>
          <div>${t("Labour value")}</div><div><b>${money(savedH * rate, "EUR")}</b></div>
          <div>${t("Model and infrastructure")}</div><div>${usd(m.cost.window_total)}</div>
          <div>${t("Human review time")}</div><div>${num(m.review_seconds.total_minutes, 1)} min</div></div>
        <p class="muted small" style="margin-bottom:0">${t("Hours saved = documents × manual minutes − actual review minutes.")}</p></div>
      <div class="card"><h2>${t("Documents by type")}</h2><div id="c-types"></div><h2 style="margin-top:18px">${t("Model tiers used")}</h2><div id="c-tiers"></div></div>
    </div>`;
  $("#range").onclick = (e) => { const c = e.target.closest("[data-d]"); if (c) { dashDays = +c.dataset.d; viewDashboard(); } };
  $("#mm").onchange = (e) => { localStorageSet("manualMin", e.target.value); viewDashboard(); };
  $("#hr").onchange = (e) => { localStorageSet("hourlyRate", e.target.value); viewDashboard(); };
  const byDate = Object.fromEntries(m.series.map((x) => [x.date, x]));
  const days = Array.from({ length: m.window_days }, (_, i) => new Date(Date.now() - (m.window_days - 1 - i) * 864e5).toISOString().slice(0, 10));
  const full = days.map((d) => byDate[d] || { date: d, docs: 0, auto: 0, review: 0, stp: null });
  const short = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit" });
  barChart($("#c-vol"), full.map((s) => ({ x: short(s.date), v: s.docs, tip: `${fmtDate(s.date)}: ${s.docs}` })));
  lineChart($("#c-stp"), full.filter((s) => s.docs).map((s) => ({ x: short(s.date), v: s.stp, tip: `${fmtDate(s.date)}: ${pct(s.stp)} (${s.docs})` })), { max: 1, fmt: (v) => pct(v, 0) });
  $("#c-acc").innerHTML = m.field_accuracy.length ? m.field_accuracy.slice(0, 12).map((f) => hbar(label(f.field), f.accuracy, `${pct(f.accuracy, 0)} · n=${f.n}`)).join("") : `<div class="empty">${t("Review some documents to measure field accuracy.")}</div>`;
  const tot = m.failed_checks.reduce((a, [, n]) => a + n, 0), titles = m.failed_check_titles || {};
  $("#c-checks").innerHTML = m.failed_checks.length ? m.failed_checks.map(([k, n]) => hbar(titles[k] ? titles[k][LANG === "de" ? 1 : 0] : k, n / tot, `${n}`, true)).join("") : `<div class="empty">${t("No failed checks.")}</div>`;
  const tc = m.by_tier.reduce((a, x) => a + x.calls, 0);
  $("#c-tiers").innerHTML = m.by_tier.length ? m.by_tier.map((x) => hbar(x.tier, x.calls / tc, `${x.calls} · ${usd(x.cost)}`)).join("") : `<div class="empty">—</div>`;
  const types = Object.entries(m.by_type), tt = types.reduce((a, [, n]) => a + n, 0);
  $("#c-types").innerHTML = (types.length ? types.map(([k, n]) => hbar(typeName(k || "other"), n / tt, `${n}`)).join("") : "") +
    `<div style="margin-top:12px" class="chips">${Object.entries(m.counts).map(([k, n]) => `${badge(k)} <span class="muted" style="margin-right:8px">${n}</span>`).join("")}</div>`;
}
const tile = (k, v, d) => `<div class="card tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`;
const hbar = (lab, frac, val, wide) => `<div class="hbar ${wide ? "wide" : ""}"><span class="truncate" title="${esc(lab)}">${esc(lab)}</span><span class="track"><i style="width:${Math.max(1, frac * 100)}%"></i></span><span class="num">${val}</span></div>`;

function tipEl() { let x = $(".tip"); if (!x) { x = document.createElement("div"); x.className = "tip"; x.hidden = true; document.body.appendChild(x); } return x; }
function showTip(e, text) { const x = tipEl(); x.textContent = text; x.hidden = false; x.style.left = e.clientX + 12 + "px"; x.style.top = e.clientY - 34 + "px"; }
function hideTip() { tipEl().hidden = true; }
function axes(W, H, P, max, fmt) {
  return [0, 0.5, 1].map((f) => f * max).map((v) => { const y = H - P.b - (v / max) * (H - P.t - P.b);
    return `<line class="gl" x1="${P.l}" x2="${W - P.r}" y1="${y}" y2="${y}"/><text class="ax" x="${P.l - 6}" y="${y + 4}" text-anchor="end">${fmt(v)}</text>`; }).join("");
}
function barChart(el, data, o = {}) {
  if (!data.length) { el.innerHTML = `<div class="empty">${t("No data yet.")}</div>`; return; }
  const W = 560, H = 200, P = { l: 40, r: 8, t: 10, b: 24 }, max = Math.max(1, ...data.map((d) => d.v)), fmt = o.fmt || ((v) => num(v, max < 4 && v % 1 ? 1 : 0));
  const bw = (W - P.l - P.r) / data.length, step = Math.ceil(data.length / 8);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img">${axes(W, H, P, max, fmt)}${data.map((d, i) => {
    const bh = (d.v / max) * (H - P.t - P.b), w = Math.max(2, Math.min(28, bw - 2 * Math.min(6, bw * 0.15))), x = P.l + i * bw + (bw - w) / 2, y = H - P.b - bh;
    const r = Math.min(4, w / 2, bh);
    return (bh > 0 ? `<path class="mark" data-i="${i}" d="M${x},${H - P.b} V${y + r} q0,-${r} ${r},-${r} H${x + w - r} q${r},0 ${r},${r} V${H - P.b} Z"/>` : "") +
      `<rect data-i="${i}" x="${P.l + i * bw}" y="${P.t}" width="${bw}" height="${H - P.t - P.b}" fill="transparent"/>` +
      (i % step === 0 ? `<text class="ax" x="${P.l + i * bw + bw / 2}" y="${H - 6}" text-anchor="middle">${esc(d.x)}</text>` : "");
  }).join("")}</svg>`;
  $$("[data-i]", el).forEach((r) => { r.onmousemove = (e) => { showTip(e, data[+r.dataset.i].tip); $$(".mark", el).forEach((m) => m.classList.toggle("hl", m.dataset.i === r.dataset.i)); };
    r.onmouseleave = () => { hideTip(); $$(".mark", el).forEach((m) => m.classList.remove("hl")); }; });
}
function lineChart(el, data, o = {}) {
  if (!data.length) { el.innerHTML = `<div class="empty">${t("No data yet.")}</div>`; return; }
  const W = 560, H = 200, P = { l: 40, r: 12, t: 10, b: 24 }, max = o.max || Math.max(...data.map((d) => d.v)), fmt = o.fmt || ((v) => v);
  const X = (i) => P.l + (data.length === 1 ? (W - P.l - P.r) / 2 : (i / (data.length - 1)) * (W - P.l - P.r)), Y = (v) => H - P.b - (v / max) * (H - P.t - P.b);
  const step = Math.ceil(data.length / 8);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img">${axes(W, H, P, max, fmt)}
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

// ------------------------------------------------------------------ master data
async function viewPOs() {
  const [pos, vendors] = await Promise.all([api("/api/pos"), api("/api/vendors")]);
  app.innerHTML = h`<h1>${t("Master data")}</h1><p class="sub">${t("Your ERP's vendor and purchase-order data. Invoices are checked against it: known vendor, bank account on file, open purchase order, amount within the order.")}</p>
    <div class="card" style="margin-bottom:18px"><h2>${t("Vendors")}</h2><form id="vform" class="row formrow">
      <input name="name" placeholder="${t("Vendor legal name")}" aria-label="${t("Vendor legal name")}" required><input name="vat_id" placeholder="${t("VAT ID")}" aria-label="${t("VAT ID")}" style="max-width:180px">
      <input name="iban" placeholder="${t("IBAN on file")}" aria-label="${t("IBAN on file")}" style="max-width:280px"><button class="primary">${t("Add vendor")}</button></form>
    ${vendors.length ? h`<table><thead><tr><th>${t("Vendor")}</th><th>${t("VAT ID")}</th><th>${t("IBAN on file")}</th><th>${t("Status")}</th><th></th></tr></thead><tbody>
      ${vendors.map((v) => `<tr><td>${esc(v.name)}</td><td class="mono">${esc(v.vat_id || "")}</td><td class="mono">${esc(v.iban || "")}</td>
        <td>${v.blocked ? `<span class="badge b-crit">${t("Blocked")}</span>` : `<span class="badge b-good">${t("Active")}</span>`}</td>
        <td class="num nowrap"><button class="xbtn" data-vblock="${v.id}" data-b="${v.blocked ? 0 : 1}">${v.blocked ? t("Unblock") : t("Block")}</button> <button class="xbtn" data-vdel="${v.id}">${t("Delete")}</button></td></tr>`).join("")}</tbody></table>
      <p class="muted small" style="margin-bottom:0">${t("Invoices from a blocked vendor, or paid to a blocked vendor's IBAN under any name, never go straight through.")}</p>`
      : `<div class="empty">${t("No vendors yet. Without vendor data, vendor and bank-account checks are skipped.")}</div>`}</div>
    <div class="card"><h2>${t("Purchase orders")}</h2><form id="poform" class="row formrow">
      <input name="po_number" placeholder="${t("PO number")}" aria-label="${t("PO number")}" required style="max-width:170px"><input name="vendor_name" placeholder="${t("Vendor name")}" aria-label="${t("Vendor name")}" required>
      <input name="amount_total" placeholder="${t("Amount")}" aria-label="${t("Amount")}" type="number" step="0.01" required style="max-width:140px">
      <select name="currency" style="max-width:90px" aria-label="currency"><option>EUR</option><option>CHF</option><option>USD</option><option>GBP</option></select>
      <button class="primary">${t("Add PO")}</button></form>
    ${pos.length ? h`<table><thead><tr><th>${t("PO number")}</th><th>${t("Vendor")}</th><th class="num">${t("Amount")}</th><th>${t("Status")}</th><th></th></tr></thead><tbody>
      ${pos.map((p) => `<tr><td class="mono">${esc(p.po_number)}</td><td>${esc(p.vendor_name)}</td><td class="num">${money(p.amount_total, p.currency)}</td><td>${p.status === "open" ? `<span class="badge b-good">${t("Open")}</span>` : `<span class="badge b-mute">${t("Closed")}</span>`}</td><td class="num"><button class="xbtn" data-del="${p.id}">${t("Delete")}</button></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${t("No purchase orders yet.")}</div>`}</div>`;
  $("#poform").onsubmit = async (e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.amount_total = Number(f.amount_total);
    try { await api("/api/pos", { method: "POST", body: f }); viewPOs(); } catch (er) { toast(er.message); } };
  $$("[data-del]").forEach((b) => (b.onclick = async () => { await api("/api/pos/" + b.dataset.del, { method: "DELETE" }); viewPOs(); }));
  $("#vform").onsubmit = async (e) => { e.preventDefault(); await api("/api/vendors", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); viewPOs(); };
  $$("[data-vdel]").forEach((b) => (b.onclick = async () => { await api("/api/vendors/" + b.dataset.vdel, { method: "DELETE" }); viewPOs(); }));
  $$("[data-vblock]").forEach((b) => (b.onclick = async () => { await api(`/api/vendors/${b.dataset.vblock}/block`, { method: "POST", body: { blocked: b.dataset.b === "1" } }); viewPOs(); }));
}

// ------------------------------------------------------------------ payments (cash-aware payment plan)
const isoToday = () => new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
function payState() {
  let st; try { st = JSON.parse(localStorageGet("payplan") || "{}"); } catch { st = {}; }
  return { start: "", horizon_days: 14, cash: {}, priority: [], ...st };
}
const PAY_STATUS = { pay_today: ["b-good", "Pay today"], scheduled: ["b-good", "On time"], late: ["b-warn", "Late"], unfunded: ["b-crit", "Unfunded"], later: ["b-mute", "Later"] };
let PAY = null, payTimer = null;

async function viewPayments() {
  PAY = payState();
  app.innerHTML = h`
    <div class="pagehead"><div><h1>${t("Payments")}</h1><p class="sub">${t("Approved, unpaid invoices planned against the cash you have. Change an assumption and the plan updates.")}</p></div>
      <div class="row" style="gap:10px"><label class="inl">${t("Plan from")} <input type="date" id="pstart" value="${PAY.start || isoToday()}" style="width:auto"></label>
      <div class="chips" id="phorizon">${[7, 14, 30].map((d) => `<button class="chip ${d === PAY.horizon_days ? "on" : ""}" data-d="${d}">${t("{d} days", { d })}</button>`).join("")}</div></div></div>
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
  if (!curs.length) box.innerHTML = `<div class="card empty">${t("No approved, unpaid invoices with a due date yet.")}</div>`;
  for (const c of curs) {
    PAY.cash[c] ||= { opening: 0, inflows: [] };
    let card = $(`[data-cur="${c}"]`, box);
    if (!card) { // inputs are rendered once so typing keeps focus; results re-render on every plan
      card = document.createElement("div"); card.className = "card paycard"; card.dataset.cur = c; box.appendChild(card);
      card.innerHTML = `<div class="paygrid"><div class="cashin"><h2>${t("{c} cash", { c: esc(c) })}</h2>
        <label>${t("Available today")}<input class="num" data-k="opening" type="number" step="0.01" value="${esc(PAY.cash[c].opening)}"></label>
        <div class="section-title" style="margin-top:14px">${t("Expected inflows")}</div><div data-inflows></div>
        <button data-addin class="small-btn">${t("+ Add inflow")}</button></div><div data-res></div></div>`;
      const renderIn = () => { $("[data-inflows]", card).innerHTML = PAY.cash[c].inflows.map((i, n) => `<div class="row inflow" style="gap:6px">
        <input type="date" data-i="${n}" data-f="date" value="${esc(i.date || "")}"><input class="num" type="number" step="0.01" placeholder="${t("amount")}" data-i="${n}" data-f="amount" value="${esc(i.amount ?? "")}">
        <button class="xbtn" data-rm="${n}" title="${t("remove")}" aria-label="${t("remove")}">✕</button></div>`).join("") || `<div class="muted small">${t("None yet. Add confirmed incoming payments.")}</div>`; };
      renderIn();
      card.addEventListener("input", (e) => {
        const x = e.target;
        if (x.dataset.k === "opening") PAY.cash[c].opening = x.value;
        else if (x.dataset.f) PAY.cash[c].inflows[+x.dataset.i][x.dataset.f] = x.value;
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
  $("#punplanned").innerHTML = p.unplanned.length ? h`<div class="card" style="margin-top:16px"><h2>${t("Not in the plan ({n})", { n: p.unplanned.length })}</h2><table><tbody>
    ${p.unplanned.map((u) => `<tr class="click" data-doc="${u.id}"><td class="muted">#${u.id}</td><td>${esc(u.vendor || "")}</td><td class="mono">${esc(u.number || "")}</td>
      <td class="num">${money(u.amount, u.currency)}</td><td class="muted">${esc(tNote(u.reason))}</td></tr>`).join("")}</tbody></table></div>` : "";
  $$("#punplanned [data-doc]").forEach((tr) => (tr.onclick = () => (location.hash = "#/review/" + tr.dataset.doc)));
}
function renderCurrency(card, c, r) {
  const s = r.summary, res = $("[data-res]", card), sh = r.first_shortfall;
  const banner = sh
    ? `<div class="banner warn"><b>${t("{a} short on {d}", { a: money(sh.amount, c), d: dayName(sh.date) })}</b> · ${t("{l} late, {u} unfunded.", { l: s.late, u: s.unfunded })}
        ${r.extra_cash_needed > 0 ? t("Find {a} by {d} to pay every invoice on time.", { a: `<b>${money(r.extra_cash_needed, c)}</b>`, d: dayName(sh.date) }) : ""}</div>`
    : s.invoices
      ? `<div class="banner ok"><b>${t("All {n} invoice(s) due in this period can be paid on time.", { n: s.invoices })}</b>${s.later ? " " + t("{n} more fall due later.", { n: s.later }) : ""}</div>`
      : `<div class="banner ok"><b>${t("Nothing falls due in the next {n} days.", { n: r.daily.length })}</b>${s.later ? " " + t("{n} more fall due later.", { n: s.later }) : ""}</div>`;
  const today = r.rows.filter((x) => x.status === "pay_today");
  const hasCash = s.invoices && r.daily.some((d) => d.balance > 0);  // an all-zero chart says nothing
  res.innerHTML = h`${banner}
    <div class="row" style="gap:20px;margin:12px 0 6px;flex-wrap:wrap">
      <span>${t("Due in this period")} <b>${money(s.due_in_window, c)}</b></span><span>${t("Pay today")} <b>${money(s.pay_today, c)}</b></span>
      <span class="spacer"></span>${today.length ? `<button class="primary" data-paytoday>${t("Mark today's {n} payment(s) as paid", { n: today.length })}</button>` : ""}</div>
    ${hasCash ? `<div class="chart paychart" data-chart></div>` : ""}
    <table><thead><tr><th title="${t("pay this supplier first")}">★</th><th>${t("Vendor")}</th><th>${t("Invoice")}</th><th>${t("Due")}</th><th class="num">${t("Amount")}</th><th>${t("Pay on")}</th><th>${t("Status")}</th><th></th></tr></thead><tbody>
      ${r.rows.map((x) => { const [cls, lab] = PAY_STATUS[x.status] || ["b-mute", x.status]; return `<tr class="click" data-doc="${x.id}">
        <td><button class="star ${x.priority ? "on" : ""}" data-prio="${x.id}" title="${t("pay this supplier first")}" aria-pressed="${!!x.priority}">${x.priority ? "★" : "☆"}</button></td>
        <td class="truncate" style="max-width:220px">${esc(x.vendor || "")}</td><td class="mono">${esc(x.number || "")}</td>
        <td class="nowrap">${x.due ? dayName(x.due) : "—"}${x.overdue_days ? ` <span class="badge b-crit">${t("{n} days overdue", { n: x.overdue_days })}</span>` : ""}</td>
        <td class="num">${money(x.amount, c)}</td><td class="nowrap">${x.pay_on ? dayName(x.pay_on) : "—"}</td>
        <td><span class="badge ${cls}">${t(lab)}</span></td><td class="muted small">${esc(tNote(x.note))}</td></tr>`; }).join("")}</tbody></table>`;
  if (hasCash) barChart($("[data-chart]", res), r.daily.map((d) => ({ x: new Date(d.date + "T12:00:00").toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit" }), v: Math.max(0, d.balance),
    tip: `${dayName(d.date)}: ${money(d.balance, c)}${d.shortfall ? " · −" + money(d.shortfall, c) : ""}` })),
    { fmt: (v) => (v >= 1000 ? num(v / 1000, v % 1000 ? 1 : 0) + "k" : num(v)) });
  $$("[data-doc]", res).forEach((tr) => (tr.onclick = (e) => { if (!e.target.closest("button")) location.hash = "#/review/" + tr.dataset.doc; }));
  $$("[data-prio]", res).forEach((b) => (b.onclick = () => { const id = +b.dataset.prio;
    PAY.priority = PAY.priority.includes(id) ? PAY.priority.filter((x) => x !== id) : [...PAY.priority, id]; replan(true); }));
  const pt = $("[data-paytoday]", res);
  if (pt) pt.onclick = async () => {
    if (!confirm(t("Mark {n} invoice(s), {a}, as paid today? They leave the plan and are recorded in the audit log.", { n: today.length, a: money(s.pay_today, c) }))) return;
    await api("/api/payments/mark-paid", { method: "POST", body: { ids: today.map((x) => x.id), paid_on: PAY.start || isoToday(), reviewer: localStorageGet("reviewer") || "reviewer" } });
    toast(t("{n} payment(s) marked as paid", { n: today.length })); replan(true);
  };
}

// ------------------------------------------------------------------ audit log
let auditFilter = "";
async function viewAudit() {
  const ev = await api("/api/events?limit=500" + (auditFilter ? "&action=" + auditFilter : ""));
  const filters = [["", "All"], ["approved,rejected", "Reviews"], ["processed,failed", "Processing"], ["paid,unpaid", "Payments"],
    ["vendor_blocked,vendor_unblocked", "Vendor changes"], ["received,deleted", "Intake"]];
  app.innerHTML = h`<h1>${t("Audit log")}</h1><p class="sub">${t("Every document received, decision taken, correction made and payment marked, with who and when. Entries are never changed.")}</p>
    <div class="card"><div class="chips" style="margin-bottom:12px">${filters.map(([v, l]) => `<button class="chip ${v === auditFilter ? "on" : ""}" data-v="${v}">${t(l)}</button>`).join("")}</div>
    ${ev.length ? h`<table><thead><tr><th>${t("When")}</th><th>${t("Document")}</th><th>${t("Event")}</th><th>${t("By")}</th><th>${t("Details")}</th></tr></thead><tbody>
      ${ev.map((e) => `<tr class="${e.document_id ? "click" : ""}" data-doc="${e.document_id ?? ""}"><td class="muted nowrap">${esc(fmtDateTime(e.at))}</td>
        <td class="muted">${e.document_id ? "#" + e.document_id : ""}</td><td class="nowrap"><b>${esc(actionLabel(e.action))}</b></td>
        <td>${esc(e.actor)}</td><td class="muted small">${esc(e.detail || "")}</td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${t("No events yet.")}</div>`}</div>`;
  $$(".chips .chip", app).forEach((c) => (c.onclick = () => { auditFilter = c.dataset.v; viewAudit(); }));
  $$("tr[data-doc]", app).forEach((tr) => { if (tr.dataset.doc) tr.onclick = () => (location.hash = "#/review/" + tr.dataset.doc); });
}

// ------------------------------------------------------------------ settings / integrations
async function viewSettings() {
  CONFIG = await api("/api/config");
  const c = CONFIG, origin = location.origin;
  app.innerHTML = h`<h1>${t("Settings")}</h1><p class="sub">${t("How documents come in, how data reaches your ERP, and how the system learns.")}</p>
  <div class="grid settings">
    <div class="card"><h2>${t("Your name")}</h2><input id="rev" value="${esc(localStorageGet("reviewer") || "")}" placeholder="${t("shown on approvals")}" aria-label="${t("Your name")}" style="max-width:280px">
      <h2 style="margin-top:20px">${t("Pipeline")}</h2><div class="kv">
      <div>${t("Provider")}</div><div class="mono">${esc(c.provider)}</div>
      <div>${t("Model cascade")}</div><div>${c.tiers.map((x, i) => `<div class="mono">${i + 1}. ${esc(x.model)}</div>`).join("")}</div>
      <div>${t("Auto-approve threshold")}</div><div>${pct(c.auto_approve_threshold, 0)}</div>
      <div>${t("Random QA sample")}</div><div>${t("{p} of automatically approved documents", { p: pct(c.audit_rate, 0) })}</div>
      <div>${t("Budget this month")}</div><div>${usd(c.month_spend_usd)} / ${usd(c.monthly_budget_usd)}</div>
      <div>${t("API access")}</div><div>${c.auth ? `<span class="badge b-good">${t("API key required")}</span>` : `<span class="badge b-warn">${t("open: set DOCFLOW_API_KEY before going live")}</span>`}</div>
      <div>${t("Grounding guard")}</div><div>${c.require_grounding ? t("on") : `<span class="badge b-warn">${t("off")}</span>`}</div></div>
      <p class="muted small">${t("Settings come from DOCFLOW_* environment variables: see .env.example.")}</p></div>
    <div class="card"><h2>${t("Get data into your ERP")}</h2>
      <p>${t("Every approved document is sent to your webhook as signed JSON.")} ${c.webhook ? `<span class="badge b-good">${t("webhook configured")}</span>` : `<span class="badge b-mute">${t("no webhook")}</span>`}</p>
      <div class="section-title">${t("Batch export")}</div><div class="row" style="gap:8px;flex-wrap:wrap">
        <a class="btn" href="/api/export.csv?doc_type=invoice">${t("Invoices CSV")}</a><a class="btn" href="/api/export.csv?doc_type=receipt">${t("Receipts CSV")}</a>
        <a class="btn" href="/api/export.json" target="_blank">${t("All approved (JSON)")}</a><a class="btn" href="/docs" target="_blank">${t("API documentation")}</a></div>
      <pre class="code">curl ${c.auth ? '-H "X-API-Key: $DOCFLOW_API_KEY" ' : ""}-F "files=@invoice.pdf" ${origin}/api/documents</pre>
      <h2 style="margin-top:20px">${t("E-invoices")}</h2><p>${t("XRechnung and ZUGFeRD / Factur-X are read straight from their XML: exact data, no AI, no cost. Approved invoices can be downloaded as XRechnung.")}</p></div>
    <div class="card"><h2>${t("Email intake")}</h2><p>${t("Point vendors (or a forwarding rule) at a dedicated mailbox. Attachments become documents.")}</p>
      <pre class="code">DOCFLOW_IMAP_HOST=imap.example.com
DOCFLOW_IMAP_USER=invoices@example.com
DOCFLOW_IMAP_PASSWORD=…
uv run docflow-email</pre></div>
    <div class="card"><h2>${t("Learning loop")}</h2><p>${t("Every correction is stored as training data. Export it to fine-tune a smaller model; it is only used if it beats the current one.")}</p>
      <a class="btn" href="/api/training/export.jsonl" target="_blank">${t("Download corrections (JSONL)")}</a>
      <pre class="code">uv run docflow-train data/train_2026_11
uv run --group train python scripts/finetune_qwen_vl.py data/train_2026_11
uv run python eval/run_eval.py --dataset jsonl:data/train_2026_11/val.jsonl --systems vlm</pre></div>
  </div>`;
  $("#rev").onchange = (e) => localStorageSet("reviewer", e.target.value);
}


// ------------------------------------------------------------------ guided tour and shortcuts
const TOUR = [
  { hash: "#/inbox", sel: "#kpis", title: "Your day at a glance", text: "What is waiting for you, what must not be paid, what falls due this week, and how much went through on its own. Click any of them." },
  { hash: "#/inbox", sel: "#drop", title: "Drop documents in", text: "PDFs, scans, phone photos or e-invoices (XRechnung, ZUGFeRD). You can drop files anywhere on the page." },
  { hash: "#/inbox", sel: "#list", title: "Everything in one list", text: "Each document with its status and, if it needs you, the one thing to look at." },
  { hash: "review", sel: ".attention, #pbody", title: "What needs your attention", text: "Plain-language reasons with the next step. Red means: do not pay until it is resolved." },
  { hash: "review", sel: "#pbody .field", title: "Check a value at a glance", text: "Click a field: it lights up on the page, and a magnified crop shows exactly what was read." },
  { hash: "review", sel: ".panel-foot", title: "Decide", text: "Approve with Ctrl+Enter, or reject. Every decision and correction lands in the audit log." },
  { hash: "#/payments", sel: "#pcur", title: "Pay on time", text: "Approved invoices planned against your cash: who gets paid when, and how much you would need to pay everyone on time." },
];
let tourAt = -1;
async function startTour(i = 0) {
  tourAt = i; localStorageSet("toured", "1");
  const st = TOUR[i];
  let hash = st.hash;
  if (hash === "review") { const n = await api("/api/review/next").catch(() => ({})); hash = n.id ? "#/review/" + n.id : null; }
  if (!hash) {  // nothing to review: skip the review steps
    const nx = TOUR.findIndex((x, k) => k > i && x.hash !== "review");
    return nx < 0 ? endTour() : startTour(nx);
  }
  if (!location.hash.startsWith(hash)) location.hash = hash;
  for (let k = 0; k < 30 && !st.sel.split(",").some((x) => $(x.trim())); k++) await new Promise((r) => setTimeout(r, 100));
  if (tourAt === i) showTourStep();
}
function endTour() { tourAt = -1; $("#tour")?.remove(); }
function showTourStep() {
  $("#tour")?.remove();
  const st = TOUR[tourAt]; if (!st) return endTour();
  const target = st.sel.split(",").map((x) => $(x.trim())).find(Boolean);
  const wrap = document.createElement("div"); wrap.id = "tour";
  const r = target ? target.getBoundingClientRect() : { left: innerWidth / 2 - 150, top: innerHeight / 3, width: 300, height: 10 };
  const spot = `<div class="tour-spot" style="left:${r.left - 6}px;top:${r.top - 6}px;width:${r.width + 12}px;height:${Math.min(r.height, innerHeight - r.top - 20) + 12}px"></div>`;
  const below = r.top + Math.min(r.height, 300) + 220 < innerHeight;
  const left = Math.max(12, Math.min(r.left, innerWidth - 372));
  const top = below ? Math.min(r.top + Math.min(r.height, 300) + 16, innerHeight - 210) : Math.max(12, r.top - 200);
  wrap.innerHTML = spot + `<div class="tour-card" role="dialog" aria-label="${esc(t(st.title))}" style="left:${left}px;top:${top}px">
    <div class="tour-n">${tourAt + 1} / ${TOUR.length}</div><h3>${esc(t(st.title))}</h3><p>${esc(t(st.text))}</p>
    <div class="row" style="gap:8px"><button data-t="end" class="ghost">${t("Skip")}</button><div class="spacer"></div>
      ${tourAt ? `<button data-t="back">${t("Back")}</button>` : ""}<button data-t="next" class="primary">${tourAt === TOUR.length - 1 ? t("Done") : t("Next")}</button></div></div>`;
  document.body.appendChild(wrap);
  $("[data-t=next]", wrap).focus();
  wrap.onclick = (e) => { const b = e.target.closest("[data-t]"); if (!b) return;
    if (b.dataset.t === "end") endTour(); else if (b.dataset.t === "back") startTour(tourAt - 1);
    else if (tourAt === TOUR.length - 1) { endTour(); toast(t("You are all set."), 2500, "ok"); } else startTour(tourAt + 1); };
}
function maybeOfferTour() {
  if (localStorageGet("toured") || $("#tourhint")) return;
  const el = document.createElement("div"); el.id = "tourhint"; el.className = "tourhint";
  el.innerHTML = `<span>${t("New here? A one-minute tour shows how Docflow works.")}</span><button class="primary" data-a="go">${t("Take the tour")}</button><button class="ghost" data-a="no">${t("Not now")}</button>`;
  el.onclick = (e) => { const a = e.target.closest("[data-a]")?.dataset.a; if (!a) return; el.remove(); localStorageSet("toured", "1"); if (a === "go") startTour(); };
  $(".pagehead")?.insertAdjacentElement("afterend", el);
}
function showShortcuts() {
  if ($("#sheet")) return $("#sheet").remove();
  const el = document.createElement("div"); el.id = "sheet"; el.className = "modal";
  const rows = [["?", t("Show or hide this help")], ["g i", t("Go to inbox")], ["g r", t("Go to the next document to review")], ["g p", t("Go to payments")],
    ["Ctrl ↵", t("Approve (in review)")], ["Alt N", t("Next uncertain field (in review)")], ["Esc", t("Close")]];
  el.innerHTML = `<div class="modal-card" role="dialog" aria-label="${t("Keyboard shortcuts")}"><h3>${t("Keyboard shortcuts")}</h3>
    <table>${rows.map(([k, d]) => `<tr><td class="nowrap">${k.split(" ").map((x) => `<kbd>${x}</kbd>`).join(" ")}</td><td>${d}</td></tr>`).join("")}</table>
    <div class="row" style="margin-top:14px;gap:8px"><button class="ghost" data-a="tour">${t("Take the tour")}</button><div class="spacer"></div><button class="primary" data-a="close">${t("Close")}</button></div></div>`;
  el.onclick = (e) => { const a = e.target.closest("[data-a]")?.dataset.a; if (e.target === el || a === "close") el.remove(); if (a === "tour") { el.remove(); startTour(); } };
  document.body.appendChild(el);
}
let gPending = 0;
window.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
  if (e.key === "Escape") { $("#sheet")?.remove(); endTour(); return; }
  if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "?") { e.preventDefault(); showShortcuts(); return; }
  if (e.key === "g") { gPending = Date.now(); return; }
  if (Date.now() - gPending < 1200) {
    const to = { i: "#/inbox", r: "#/review", p: "#/payments", d: "#/dashboard" }[e.key];
    if (to) { e.preventDefault(); location.hash = to; } gPending = 0;
  }
});
window.addEventListener("resize", () => { if (tourAt >= 0) showTourStep(); });

renderChrome();
initGlobalDrop();
route();
