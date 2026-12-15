# Changelog

## 0.4.0 (2026-12-16)

### Added
- **Overview strip** on the inbox: documents waiting for you, "do not pay" alerts, the amount falling due in the next 7 days, and the share processed automatically. Each one is clickable and filters the list or opens the right screen.
- **"Seen on page" evidence:** focusing a field shows a magnified crop of exactly where that value sits on the document, or says plainly that the value was not found on the page.
- **Guided tour** (seven steps, offered once to new users, and under "Take the tour") and a **keyboard shortcut sheet** (`?`, plus `g i`, `g r`, `g p`, `g d` to move between screens).
- **Drop files anywhere** in the window; uploads from another screen open the inbox.
- Live progress for documents being read, an "All done" state when nothing waits for review, a friendly page for missing documents, and green / red toasts for success and errors.

### Fixed
- "Load sample documents" left the inbox empty (the list refreshed before the samples existed and never again) and the button stayed disabled.
- Clicking an attention item that has no field (hidden text, injection) threw a JavaScript error.
- On phones the inbox was 1052px and the review screen 763px wide; every screen now fits a 390px display.
- A missing document showed a raw error; picking the same file twice in a row did not upload it again.
- Upload errors now name the files that could not be read.

### Tested
- An end-to-end browser run (Playwright with Edge) clicks through every screen and flow in English and German and on a phone-sized display, and fails on any JavaScript error, failed request or horizontal overflow: 19 of 19 steps pass with no problems.

## 0.3.0 (2026-12-12)

### Added
- **E-invoices: XRechnung, ZUGFeRD / Factur-X, Peppol UBL** (`einvoice.py`). German businesses must accept e-invoices since 1 January 2025. Bare XML files (UBL or CII syntax) and PDFs with embedded XML are read straight from the XML: exact values, no model call, no cost. XML-only invoices get a readable page for the review screen. For ZUGFeRD / Factur-X, the new `einvoice_mismatch` check compares the XML with the visible PDF (invoice number, total, IBAN), because a PDF that shows one IBAN while its XML pays another is a known fraud pattern. Approved invoices can be downloaded as XRechnung 3.0 UBL (`GET /api/documents/{id}/xrechnung.xml`). XML with DOCTYPE or entity declarations is refused.
- **Guard against manipulated documents** (`guard.py`). New checks `injection` (text addressed to the AI or asking to skip checks, in English, German, French and Italian), `bank_change` (the invoice announces new bank details) and `hidden_text` (PDF text that is not visible on the page: white, invisible render mode or microscopic, confirmed against the rendered page so white text on a dark banner is not flagged). Hidden words are kept away from the model and from grounding. The extraction prompts now say that the document is data, never instructions.
- **Plain-language rulebook** (`rules.py`, `GET /api/rules`). Every check and routing reason has a short title and a concrete next step in English and German, and a severity: *stop* (fraud or payment safety) or *check*. The review screen shows "What needs your attention" instead of the technical routing string; the inbox and dashboard use the same titles.
- **German user interface.** Every screen in German and English (switch in the top bar; defaults to the browser language), with numbers, amounts and dates in the chosen locale. German dates can be typed as `17.08.2026`.
- **Damaged documents** (`enhance.py`). Tilted scans and photos are straightened at intake. When OCR reads a page poorly, it retries on cleaned copies (stain, shadow and fold removal, contrast stretch, despeckle, local threshold, 2x) and keeps the best reading; on pages with detected damage, words that only the cleaned copy finds (a faded footer, a line under a stain) are merged in. Payment-QR decoding retries the same way. Truncated images are salvaged, a broken PDF page is skipped instead of failing the file, and a model tier that crashes on a garbled page falls through to the next tier. The audit log names the damage found. Settings `DOCFLOW_DESKEW` and `DOCFLOW_ENHANCE_PAGES`.
- New check `payment_term`: more than a year between invoice date and due date means one of the dates is misread (found by the eval: a blurred "2025" read as "2020").
- New check `iban_not_extracted`: the page shows an IBAN (or the payment QR carries one) but none was extracted. Bank details must never be dropped silently.
- `synth.damage()` simulates paper damage (stain, crease, fade, specks, torn corner, water, tilt). `eval/run_eval.py --dataset damaged:N` benchmarks it; `docflow seed` includes a few damaged scans.
- Tesseract is found in its standard install folders when it is not on `PATH` (or via `DOCFLOW_TESSERACT_CMD`), and only installed language packs are requested.

### Changed
- UI: calmer layout with larger type, sentence-case table headers, the cost column removed from the inbox, technical detail behind "Technical detail" / "Details", an e-invoice badge, and an empty cash chart hidden in the payment plan.
- `.gitignore` also covers secrets (`.env.*`, keys), AI-assistant and editor context files, build output, coverage and logs.

### Fixed
- Baseline extractor: the tax label `ust` matched inside words such as "Industrial", while German "Umsatzsteuer" was not recognised at all; labels now match whole words. A VAT ID such as `NL123456789B01` was taken for an IBAN; candidates are now chosen by an `IBAN` label and the mod-97 checksum, and an OCR-misread IBAN is kept (so it fails the checksum and goes to review) instead of dropped.
- Baseline extractor: no due date was found when OCR dropped the umlaut ("Fallig am"), which also hid an implausible payment term.
- A crashed Tesseract process failed the whole eval run; OCR now retries once and then skips only that page.
- `pypdfium2` 5.15.1 was yanked upstream (objects not closed on interpreter exit); now 5.15.2.
- `eval/run_eval.py` printed a report full of zeros when Tesseract was missing; it now stops with an explanation.

## 0.2.0 (2026-12-11)

### Added
- **Payment QR codes** (`payqr.py`): Swiss QR-bill (SPC 0200) and EPC GiroCode decoding with zxing-cpp. New checks `qr:iban`, `qr:total`, `qr:currency` and `qr:reference` compare the extraction with the QR. A QR match counts as strong corroboration, like arithmetic.
- **Payment plan** (`payplan.py`, *Payments* screen, `POST /api/payplan`): schedules approved, unpaid invoices against opening cash and dated inflows, per currency, and reports the first shortfall and the extra cash needed. Supports supplier priority and marking payments as paid (`POST /api/payments/mark-paid`, `POST /api/payments/{id}/unpay`).
- **Audit log**: append-only `events` table, a timeline on every document, an *Audit log* page and `GET /api/events`.
- **Payment rules**: `payment_reference` (RF ISO 11649, Swiss QR reference mod-10), `qr_iban`, `total_positive`, check digits for German VAT IDs (ISO 7064 MOD 11,10) and Swiss UIDs (mod-11).
- **Vendor block list**: `vendor_blocked` and `iban_blocked` (a blocked IBAN is caught under any vendor name). Block / unblock in *Master data* or with `POST /api/vendors/{id}/block`.
- New invoice field `payment_reference`.
- **PDF text-layer grounding**: word boxes for born-digital PDFs come from the PDF itself, so there is no Tesseract dependency for them.
- **Grounding guard** (`DOCFLOW_REQUIRE_GROUNDING`, on by default): a document with no text layer and no OCR is never auto-approved.
- **API-key auth** (`DOCFLOW_API_KEY`): header, bearer token or cookie. The UI asks for the key once.
- Additive schema migration: new columns are added to existing databases on startup.
- Demo data: issue dates relative to today, and EPC GiroCodes on EUR invoices.
- GitHub Actions CI (ruff, pytest with Tesseract, Docker build and smoke test), ruff config, MIT license.

### Fixed
- A due date in the future failed `date:due_date` and sent every current invoice to review. Only issue-type dates must be in the past now; due dates are flagged only when more than 3 years ahead.
- With Tesseract missing, there was no grounding at all, so a hallucinated IBAN with a valid checksum was auto-approved.
- pdfium was called from several worker threads at once, which crashed the process. All pdfium use now goes through one lock.
- Files were written in the Windows system codepage instead of UTF-8 (ground-truth sidecars, training export, eval reports).
- The Docker image's default SQLite path was not writable. It now defaults to `/data/docflow.db`.
