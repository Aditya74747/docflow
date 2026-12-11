# Docflow: VLM document processing with validation and human review

Docflow turns invoices, receipts, purchase orders and delivery notes (PDFs, scans or phone photos) into **validated, ERP-ready JSON**. A person only sees the documents the system is unsure about.

![Docflow pipeline](docs/pipeline.svg)

- **Backend:** FastAPI + Postgres + Redis/RQ workers + Pydantic schemas
- **Models:** any OpenAI-compatible endpoint (Ollama, vLLM, OpenRouter, LM Studio, OpenAI) through one client
- **UI:** built-in web UI (inbox, review, payments, dashboard, master data, audit log, integrations). No build step.
- **Packaging:** `uv` for environments, Docker Compose for deployment

![Review screen](docs/3_review_total_highlight.png)

### New in 0.2

- **Payment QR cross-check.** Swiss QR-bills and EPC GiroCodes are decoded from the page and compared with what the model read (IBAN, amount, currency, reference). [More](#payment-qr-codes)
- **Cash-aware payment plan.** Approved invoices are scheduled against the cash you have and the cash you expect. The plan shows which supplier slips, by how many days, and how much extra cash would prevent it. [More](#payment-plan)
- **Stricter payment rules.** RF and QR reference checksums, the QR-IBAN rule, German and Swiss VAT-ID check digits, blocked vendors and blocked IBANs, and non-positive totals.
- **Grounding without Tesseract.** Born-digital PDFs are grounded on their own text layer. A document that cannot be grounded at all is never auto-approved.
- **Audit log, API-key auth and CI.** Plus a fix: due dates in the future no longer fail validation.

The [CHANGELOG](CHANGELOG.md) has the full list.

---

## Quick start

### 1. Run it now, no GPU or API key needed

```bash
uv sync
uv run docflow serve            # http://localhost:8000  (SQLite + in-process queue by default)
```

Open the UI, click **Load sample documents**, and work through the review queue.

Out of the box, the `ocr` provider (Tesseract + rules) does the extraction. It lets you try the whole workflow offline, and it is also the baseline we benchmark against. Install Tesseract for scans and photos (`apt install tesseract-ocr tesseract-ocr-deu` / `brew install tesseract tesseract-lang` / [Windows installer](https://github.com/UB-Mannheim/tesseract/wiki)). Born-digital PDFs work without it, because Docflow reads their text layer.

### 2. Plug in a VLM (local, zero marginal cost)

```bash
ollama pull qwen3-vl:8b         # or qwen3-vl:4b-instruct on small GPUs / CPU
export DOCFLOW_PROVIDER=openai
export DOCFLOW_TIERS='[{"name":"local","base_url":"http://localhost:11434/v1","model":"qwen3-vl:8b"}]'
uv run docflow serve
```

### 3. Production stack

```bash
cp .env.example .env            # pick a model setup (A–D) in the file
docker compose up -d                            # api + 2 workers + postgres + redis
docker compose --profile ollama up -d           # + local Ollama on your GPU
docker compose exec ollama ollama pull qwen3-vl:8b
docker compose --profile email up -d            # + IMAP intake
docker compose up -d --scale worker=6           # more throughput
```

Single container without Postgres or Redis (SQLite in the `/data` volume):

```bash
docker build -t docflow .
docker run -p 8000:8000 -v docflow-data:/data -e DOCFLOW_API_KEY=change-me docflow
```

Set `DOCFLOW_API_KEY` before exposing the API beyond localhost. Clients send `X-API-Key: <key>` or `Authorization: Bearer <key>`. The web UI asks for the key once and keeps it in a cookie. `/api/health` stays open for load balancers.

---

## One interface for every model

Every backend speaks `POST /v1/chat/completions` with image parts and `response_format`. A model is therefore just configuration:

```jsonc
// DOCFLOW_TIERS: tried in order; a document only reaches the next tier when it fails validation
[
  {"name": "local",  "base_url": "http://ollama:11434/v1",       "model": "qwen3-vl:8b"},
  {"name": "hosted", "base_url": "https://openrouter.ai/api/v1", "model": "qwen/qwen3-vl-30b-a3b-instruct",
   "api_key": "sk-or-…", "price_in": 0.13, "price_out": 0.52}
]
```

| Backend | Structured output | Per-field logprobs | Notes |
|---|---|---|---|
| **vLLM** | `json_schema`, grammar-constrained | yes (`"logprobs": true`) | best throughput; best confidence signal |
| **Ollama** (self-hosted) | `json_schema` via llama.cpp grammar | not via the OpenAI endpoint | simplest local option |
| **OpenRouter** | `json_schema` on providers that support it | provider-dependent | Docflow sends `provider.require_parameters=true` so requests only go to providers that honour the schema |
| **Ollama Cloud** | accepts the schema but **does not enforce it** | n/a | set `"structured": "json_object"`; Docflow then validates with Pydantic and retries |

Every response is parsed into the Pydantic model. If parsing fails (e.g. a backend that ignores the schema), the model gets one repair turn that shows it the validation error. The result is always schema-valid JSON or an explicit failure, never half-parsed data.

---

## What happens to a document

### 1. Intake
- **Sources:** upload (UI or API), an IMAP mailbox (`docflow-email`), or `docflow process <folder>`.
- **Normalisation:** PDFs are rendered with pdfium. Photos are EXIF-rotated, flattened to RGB and **downscaled to 1600px**. VLM image tokens scale with pixels, so this is the biggest single cost lever: a 12 MP phone photo costs about 4× the tokens of the same page at 1600px with no accuracy gain.
- **Dedupe:** SHA-256 catches byte-identical re-sends. The `duplicate` validation rule catches the same invoice sent twice as different files.
- **Page text:** for born-digital PDFs, the word boxes come from the PDF's own text layer, which is exact, instant and needs no Tesseract. Scans and photos go through Tesseract. These boxes drive grounding and the review highlights.
- **Payment QR:** every page is scanned for a Swiss QR-bill or an EPC GiroCode (see [Payment QR codes](#payment-qr-codes)).

### 2. Classification
A cheap call on a 768px thumbnail with an enum schema: `invoice | receipt | purchase_order | delivery_note | other`. When logprobs are available, confidence is the token probability of the label rather than the model's self-report.

### 3. Extraction
There is one Pydantic schema per type in `src/docflow/schemas.py`. The same class drives:
- the constrained-decoding schema (made strict: refs inlined, all keys required, nullable, `additionalProperties: false`),
- output parsing,
- the review form,
- the ERP export.

Adding a document type (contract, insurance claim, KYC ID) means adding a model and its rules. Nothing else changes.

### 4. Validation (`src/docflow/validation.py`)

| Rule | Catches |
|---|---|
| `line_math`: qty × unit price = amount (net or gross) | digit misreads in a row |
| `lines_sum`: Σ line amounts = subtotal (or total) | missed / duplicated rows |
| `totals`: subtotal + tax = total | misread totals |
| `vat_math` / `vat_rate`: Σ amount × rate = tax; implied rate is a real rate | wrong VAT |
| `total_is_gross`: total equals the net sum while lines carry VAT | subtotal returned as total |
| `date:*`, `due_after_issue` | impossible, future or swapped dates |
| `iban`: mod-97 + country length | IBAN misreads |
| `iban_master`: IBAN = vendor master IBAN | **bank-detail-change fraud** |
| `vendor_master`: vendor matches the ERP vendor list | wrong vendor, new vendor |
| `po_exists`, `po_vendor`, `po_amount` | unknown/closed PO, wrong vendor, over-billing |
| `duplicate`: same vendor + invoice number already processed | double payment |
| `vendor_blocked`, `iban_blocked`: vendor or IBAN on the block list | paying a sanctioned / terminated vendor, even under a new name |
| `payment_reference`: RF creditor reference (ISO 11649) or 27-digit QR reference (mod-10) | reference misreads, so the payment can't be matched |
| `qr_iban`: a Swiss QR-IBAN needs a QR reference, and vice versa | payments the bank will reject |
| `qr:iban`, `qr:total`, `qr:currency`, `qr:reference`: extraction = payment QR | misreads, and a printed IBAN that differs from the one encoded |
| `total_positive` | credit notes and sign errors sent down the invoice path |
| `currency`, `vat_id_format` (incl. DE and CH check digits), `required:*` | format errors, missing fields |

`error` blocks straight-through processing; `warning` is shown to the reviewer but does not block.

### 5. Confidence and routing (`src/docflow/pipeline.py`)

Per-field confidence combines three signals:

1. **Model signal:** the lowest token probability inside that field's value, from logprobs mapped onto JSON spans (`jsonspans.py`). Without logprobs, a fixed prior is used.
2. **Grounding:** Tesseract word boxes are searched for the value (numeric match for amounts, calendar match for dates, exact for IDs, fuzzy for text). A value that appears nowhere on the page is down-weighted. These boxes are also what the review UI highlights.
3. **Validation:** a failed check caps every field it touches at 0.5. Passing an **arithmetic** check (sum, totals, line math, VAT) or matching the **payment QR** raises the fields involved to 0.97, because two independent sources agreeing is strong evidence. Well-formedness checks (IBAN checksum, PO exists) deliberately do *not* raise confidence; see the failure walkthrough below.

A document is **auto-approved** only if all of the following hold:
- the values could be grounded on the page (PDF text layer or OCR). Without either, an invented value looks exactly like a read one, so the document goes to review. Turn this off with `DOCFLOW_REQUIRE_GROUNDING=false` only if you accept that risk;
- the type is known and confidently classified;
- no `error` check fails;
- every critical field (`vendor_name, invoice_number, invoice_date, currency, total`) is at or above the threshold (default 0.90);
- IBAN and PO number are at or above the threshold when present;
- the total is corroborated by line items or subtotal + tax.

Everything else goes to review, with the reasons listed.

A random **QA audit** sample (default 3%) of auto-approved documents also goes to review. That is how you *measure* straight-through precision in production instead of assuming it.

### 6. Review UI
- The page image has every extracted field boxed. Low-confidence fields are red; the active field is amber.
- Click a box to jump to its field, or focus a field to scroll the page to it.
- Failing checks are listed first. Passed checks collapse into a single line.
- **Validation re-runs live as you type**: fix a line amount and watch `lines_sum` turn green.
- Keyboard: <kbd>Alt N</kbd> jumps to the next uncertain field, <kbd>Ctrl ↵</kbd> approves. Approving with a failing check needs a second confirmation.
- Review time is recorded per document, which feeds the "median review time" and "hours saved" metrics.

### 7. ERP hand-off
- **Push:** every approved document is POSTed to `DOCFLOW_WEBHOOK_URL`, signed with HMAC-SHA256 (`X-Docflow-Signature`). Point it at n8n/Make, SAP CPI, a Dynamics/NetSuite connector or your own middleware.
- **Pull:** `GET /api/export.json?since=…` returns canonical payloads; `GET /api/export.csv?doc_type=invoice` returns one row per line item with the header fields repeated (the shape most ERP import tools expect).
- Full OpenAPI docs are at `/docs`.

### 8. Payment QR codes
Many European invoices carry a machine-readable payment QR: the **Swiss QR-bill** (SPC 0200, mandatory in Switzerland) or the **EPC GiroCode** (SEPA credit transfer, common in Germany, Austria and the Netherlands). The issuer's accounting software wrote it, so it is an *independent second reading* of the payment fields. `payqr.py` decodes it with zxing-cpp, and validation compares it with the extraction:

- If they agree, IBAN and total are corroborated as strongly as by arithmetic.
- If they disagree, one of them is wrong: either the model misread the page, or the printed IBAN was altered after the QR was generated. The document goes to review with the QR value shown.

The QR is deliberately **not** given to the model. If it were, the model would copy it and the cross-check would prove nothing.

### 9. Payment plan
![Payment plan](docs/8_payments.png)

Validation answers "may we pay this invoice?". The **Payments** screen answers the next question an AP clerk has: "with the cash I have, and when more arrives, what can I pay on time?"

- Enter the cash available today and expected inflows by date, per currency.
- Approved, unpaid invoices are scheduled in order: starred suppliers first, then earliest due date. Each is paid on its due date (or today, if overdue) if the cash on that day and every later day covers it. Otherwise it moves to the first funded day (late) or stays unfunded.
- The banner shows the first day cash runs short and the extra cash that would let every invoice be paid on time, for example "EUR 4,000 short on Wed · find EUR 4,000 by Wednesday". This gap does not depend on the scheduling order.
- Change any number and the plan recalculates. *Mark today's payments as paid* removes them from the plan and logs them in the audit trail.
- Invoices without a due date are listed separately instead of being guessed.

The logic is pure functions in `payplan.py` (`POST /api/payplan`), with tests reproducing the worked example.

### 10. Audit log
Every step is written to an append-only `events` table: received, processed (with the model, the text source and the routing reasons), sampled for QA, approved or rejected (with the corrected fields, and any checks overridden), exported, paid, vendor blocked. It appears as a timeline on each document and as a filterable **Audit log** page (`GET /api/events`). Events have no foreign key, so a deleted document's history survives.

### 11. Learning loop
Every field a reviewer changes is stored in `corrections` (predicted value, corrected value, model, confidence).

```bash
uv run docflow-train data/train_2026_11                 # reviewed docs → train/val JSONL (+ images)
uv run --group train python scripts/finetune_qwen_vl.py data/train_2026_11 \
      --base Qwen/Qwen3-VL-2B-Instruct --out models/docflow-2b-2026-11
vllm serve models/docflow-2b-2026-11 --port 8001
uv run python eval/run_eval.py --dataset jsonl:data/train_2026_11/val.jsonl \
      --systems vlm --base-url http://localhost:8001/v1 --model models/docflow-2b-2026-11
```

- The export oversamples corrected documents, since those are the ones the model got wrong. The train/val split is by document, so a document never lands in both.
- Promote the fine-tuned model to tier 0 only if it matches the current tier 0 on the held-out set (field F1 **and** STP precision).
- Cost falls because a small model that knows *your* vendors' layouts lets you skip the big tier for most documents.

### 12. Monitoring
The dashboard (`/api/metrics`) shows:
- straight-through rate, and the audited precision of auto-approvals;
- accuracy per field (measured on reviewed documents);
- cost per document and per 1,000 documents, plus monthly spend against budget;
- latency p50/p95 and median review time;
- the reasons documents went to review, and how much work each model tier did;
- an hours-saved estimate (documents × manual minutes − actual review minutes).

---

## Keeping cost under budget

| Lever | Where | Effect |
|---|---|---|
| Downscale to 1600px, max 4 pages | `intake.py` | image tokens ∝ pixels |
| Classify on a 768px thumbnail, ~60 output tokens | `providers.py` | classification costs a small fraction of extraction |
| **Cascade**: cheap/local tier first, escalate only on failed validation or low confidence | `pipeline.run_extraction` | most docs never touch the expensive tier |
| **Budget guard**: paid escalation stops at 90% of `DOCFLOW_MONTHLY_BUDGET_USD` | `pipeline._tier_allowed` | hard ceiling; tier 0 (self-hosted) always runs |
| Honest cost accounting: API tokens × price, or GPU $/h × seconds for self-hosted | `llm._cost`, `spend_ledger` | cost/doc is comparable across setups |
| Monthly fine-tune of a 2–4B model | learning loop | shifts traffic to the cheapest tier over time |

---

## Evaluation

```bash
uv run python eval/run_eval.py --dataset synthetic:200 --systems baseline
uv run python eval/run_eval.py --dataset sroie:data/SROIE/test --systems baseline,vlm \
      --base-url http://localhost:11434/v1 --model qwen3-vl:8b
uv sync --group eval && uv run python eval/run_eval.py --dataset cord:100 --systems baseline,vlm --model …
uv run python eval/run_eval.py --dataset dir:my_phone_photos --systems baseline,vlm   # <file>.json = ground truth
uv run python scripts/prepare_kaggle_invoices.py path/to/archive.zip   # Kaggle: osamahosamabdellatif/high-quality-invoice-images-for-ocr
uv run python eval/run_eval.py --dataset kaggle:data/datasets/kaggle_invoices_ocr --systems vlm --model gemma3:4b --limit 50
```

**Datasets:**
- `synthetic` generates invoices in 3 layouts and 4 locales (DE/UK/US/NL number and date formats), with about half degraded into phone photos (perspective, rotation, uneven lighting, blur, JPEG).
- `sroie` reads the ICDAR-2019 task-3 layout (`img/`, `key/`).
- `cord` pulls `naver-clova-ix/cord-v2` from Hugging Face.
- `dir:` takes your own files with ground-truth sidecars.

**Metrics:**
- field P/R/F1 (micro and per field), critical-field document accuracy;
- **straight-through rate**;
- **STP precision**: how many auto-approved documents were actually correct. This is the number that matters for safety.
- **error catch rate**: how many bad documents were routed to review;
- cost per 1,000 documents, tokens per document, escalation rate, latency.

### Measured so far: Tesseract + regex baseline, 200 synthetic invoices (105 PDF / 95 phone photo)

| Metric | baseline |
|---|---|
| Field micro-F1 | 78.5% |
| Field precision / recall | 95.2% / 66.8% |
| Critical fields all correct (per doc) | 59.0% |
| Straight-through rate | **31.5%** |
| STP precision (auto-approved docs correct) | **100%** (63 / 63) |
| Error catch rate (bad docs sent to review) | **100%** (82 / 82) |
| Cost per 1,000 docs | $0 (CPU only) |
| Latency p50 / p95 | 0.7 s / 1.0 s |

Full per-field table: [`docs/eval_baseline_synthetic200.md`](docs/eval_baseline_synthetic200.md).

**How to read this:**
- The validation and routing layer makes even a weak extractor *safe*: nothing wrong went straight through.
- But the baseline only automates about a third of documents. It misses line items, tax amounts and anything off-template.
- On clean synthetic layouts the baseline is flattered. Expect it to do much worse on SROIE/CORD and real phone photos.
- The job of the VLM is to raise the straight-through rate while keeping STP precision at 100%. That is the comparison to report.

These numbers come from `eval/run_eval.py`, which runs Tesseract on rendered page images. The live pipeline now uses the PDF text layer for born-digital PDFs instead, which can only make grounding more exact. The eval path was kept as is so the numbers stay comparable.

**VLM numbers are not included yet.** They were not run in the build environment (no GPU, no model API access). Run the commands above against your Ollama/vLLM/OpenRouter endpoint to fill in the `vlm` column. Then add 20–50 of your own phone photos via `dir:` with hand-labelled JSON, because that is where template OCR breaks.

Also note: 63 auto-approvals is a small sample. 100% observed means "no errors seen", not "never wrong". The QA audit in production exists to keep measuring it.

---

## Failure walkthroughs

### 1. An OCR misread caught twice
![page](docs/failure_iban_page.jpg)

`inv_0004_photo.jpg` (synthetic, phone-photo degradation). The page clearly prints:

![IBAN crop](docs/failure_iban_crop.png)

| | IBAN |
|---|---|
| printed | `DE44 3704 0044 7448 3821 12` |
| extracted | `DE44 3704 0044 7448 3821 32` |

Blur turned a `1` into a `3`. Grounding could not catch it, because the wrong value came *from* the OCR, so it "appears on the page". Two independent rules fired:
- `iban`: mod-97 checksum failed;
- `iban_master`: the IBAN differs from the one on file for Nordwind Logistik AG.

The document went to review with "possible bank-detail fraud, verify by phone" at the top. Without validation, this invoice would have been paid into a non-existent account, or with a different digit, someone else's.

### 2. A hallucinated IBAN that *passed* the checksum (a bug the tests found)
`tests/test_pipeline.py::test_hallucinated_value_goes_to_review` feeds the pipeline an extraction whose IBAN is perfectly valid (`DE89 3704 0044 0532 0130 00`) but **not printed on the invoice**. In the first version this document was **auto-approved**:
- grounding correctly lowered the IBAN's confidence (not found on the page);
- but the passed mod-97 check then *raised* it back to 0.97, because every passed check was treated as corroboration.

A checksum proves a string is *well-formed*, not that it was *read correctly*. A model that invents an IBAN produces well-formed ones.

**The fix:**
- only arithmetic checks, which tie several independently read numbers together, can vouch for a value;
- IBAN and PO number became "critical if present";
- the vendor master check catches the case where the invented IBAN differs from the one on file.

The test now asserts the document goes to review.

---

## Project layout

```
src/docflow/
  config.py        env-driven settings, ModelTier (one rung of the cascade)
  schemas.py       Pydantic schemas per doc type, strict JSON-schema export, critical fields
  intake.py        PDF/photo → normalised page images
  ocr.py           PDF text-layer + Tesseract word boxes, amount/date normalisation, value localisation
  payqr.py         Swiss QR-bill / EPC GiroCode decoding and parsing
  llm.py           OpenAI-compatible client: strict output, repair turn, cost, logprob confidence
  jsonspans.py     JSON leaf → char span → token logprobs → per-field confidence
  providers.py     openai | ocr (baseline) | mock (tests)
  baseline.py      Tesseract + regex extractor (the comparison point)
  validation.py    business rules
  pipeline.py      classify → cascade extract → validate → score → route
  payplan.py       cash-aware payment scheduling (pure functions)
  service.py       ingest + queue (RQ or in-process)
  api.py           REST API + metrics + export + static UI
  email_intake.py  IMAP poller
  training.py      corrections → fine-tuning dataset
  synth.py         synthetic invoices + phone-photo degradation
  static/          web UI (vanilla JS)
eval/run_eval.py   benchmark harness
scripts/finetune_qwen_vl.py   LoRA fine-tune (Qwen3-VL / Qwen2.5-VL)
tests/             39 tests: validation, payment rules, QR codes, payment plan, client, cascade, API, auth, migration
.github/workflows/ci.yml   lint + tests + Docker build and smoke test on every push / PR
```

## Tests

```bash
uv run pytest -q
```

The suite covers:
- the OpenAI-compatible path against a fake server: schema request, image parts, repair turn, token accounting, logprob → field confidence;
- cascade escalation only on failure;
- the budget guard blocking paid escalation;
- hallucinated values going to review;
- downscaling of phone photos;
- every validation rule, including IBAN fraud, blocked vendors, payment references and VAT-ID check digits;
- payment QR parsing, and decoding a QR rendered into a real PDF;
- the payment plan, including the worked shortfall example;
- grounding: the PDF text layer, and a photo with no OCR going to review;
- API-key auth, mark-paid, the audit log, and migrating a v0.1 database;
- the full upload → review → corrections → metrics → CSV/JSONL export flow.

## Limitations and next steps
- **Tables longer than one page:** pages are sent together (up to `max_pages`). Very long statements need page-chunked extraction with line merging.
- **Handwriting and stamps:** these depend entirely on the model; consider a separate stamp/signature-present check for delivery notes.
- **Migrations:** schema creation is `create_all` behind an advisory lock, plus an additive step that adds new nullable or defaulted columns to existing tables (that is how a 0.1 database picks up the 0.2 columns). Renames and type changes need Alembic.
- **Auth:** one shared API key (`DOCFLOW_API_KEY`), and reviewer names are self-declared. For named users and roles, put Docflow behind your SSO / reverse proxy.
- **Payment plan:** it proposes, it does not pay. Marking invoices as paid is a manual step; there is no bank (EBICS / camt) integration yet.
- **Baseline extractor:** the regex baseline matches `ust` inside "Industrial" as a tax label and can take a NL VAT ID for an IBAN. Validation catches both (the payment QR flags the IBAN), but the baseline is weaker than it needs to be. It was left unchanged so the published numbers stay reproducible.
- **Ollama logprobs:** they are not exposed on the OpenAI endpoint, so confidence relies on grounding and validation there. Use vLLM if you want model-calibrated confidence.

## Contributing

```bash
uv sync                 # includes ruff and pytest
uv run ruff check .
uv run pytest -q
```

CI (`.github/workflows/ci.yml`) runs the same lint and tests with Tesseract installed, then builds the Docker image and checks `/api/health`.

## Acknowledgements

Several 0.2 features were inspired by [OculAI](https://github.com/beSaif/oculai) (Team Invincibles, Hack Apertus Basel, Apache-2.0): Swiss QR-bill decoding as an independent reading of the payment fields, the QR-IBAN / QR-reference and Swiss UID checks, a vendor block list, the audit trail, and their proposal for a cash-aware payment scheduler. The implementations here are Docflow's own.

## License

MIT, see [LICENSE](LICENSE).
