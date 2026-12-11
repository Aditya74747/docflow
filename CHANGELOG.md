# Changelog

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
