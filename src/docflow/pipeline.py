"""Orchestration: classify -> extract (cost cascade) -> validate -> score -> route."""
from __future__ import annotations

import json
import logging
import re
import time
import traceback
from pathlib import Path

from rapidfuzz import fuzz
from sqlalchemy import func

from . import db
from .config import ModelTier, get_settings
from .export import export_document
from .guard import confirm_hidden
from .intake import load_pages
from .llm import LLMResult
from .ocr import locate, ocr_available, ocr_words_robust, pdf_text_words, words_to_text
from .payqr import decode_payment_qr
from .providers import Provider, get_provider
from .schemas import CRITICAL, CRITICAL_IF_PRESENT, REGISTRY
from .validation import errors, validate

log = logging.getLogger("docflow.pipeline")

AMOUNT_KEYS = {"subtotal", "tax_amount", "total", "amount", "unit_price", "quantity", "vat_rate"}
ID_KEYS = {"invoice_number", "po_number", "vendor_iban", "vendor_vat_id", "delivery_note_number", "sku", "payment_reference"}
# Arithmetic checks tie several independently-read numbers together: a value that satisfies
# them is almost certainly read correctly. Well-formedness checks (IBAN checksum, PO exists)
# are NOT in this list: a hallucinated IBAN can have a valid checksum. "qr" is the payment QR
# code: an independent machine-readable copy of IBAN / amount written by the issuer's software.
STRONG_CHECKS = ("lines_sum", "totals", "line_math", "vat_math", "qr")
CURRENCY_SYMBOLS = {"EUR": ["€", "EUR"], "USD": ["$", "USD"], "GBP": ["£", "GBP"], "CHF": ["CHF"], "MYR": ["RM", "MYR"]}


def flatten(data, prefix="") -> dict:
    out = {}
    if isinstance(data, dict):
        for k, v in data.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else k))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out.update(flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = data
    return out


def leaf_key(path: str) -> str:
    return re.split(r"[.\]]", path)[-1].lstrip("[")


def field_kind(path: str) -> str:
    k = leaf_key(path)
    if k in AMOUNT_KEYS:
        return "amount"
    if k.endswith("date") or k == "date":
        return "date"
    if k in ID_KEYS:
        return "id"
    if k == "currency":
        return "currency"
    return "text"


class DBLookup:
    def __init__(self, s, doc_id: int | None):
        self.s, self.doc_id = s, doc_id

    def get_po(self, po_number):
        po = self.s.query(db.PurchaseOrder).filter(func.upper(db.PurchaseOrder.po_number) == po_number.upper()).first()
        if not po:
            # vendors often drop the prefix ("4500014" for "PO-4500014"): match on the digits
            digits = re.sub(r"\D", "", po_number)
            if len(digits) >= 5:
                po = next((p for p in self.s.query(db.PurchaseOrder).filter(db.PurchaseOrder.po_number.contains(digits))
                           if re.sub(r"\D", "", p.po_number) == digits), None)
        if not po:
            return None
        return {"po_number": po.po_number, "vendor_name": po.vendor_name, "amount_total": po.amount_total,
                "status": po.status, "currency": po.currency}

    def vendors(self):
        vs = self.s.query(db.Vendor).all()
        return [{"name": v.name, "vat_id": v.vat_id, "iban": v.iban} for v in vs] or None

    def find_duplicate(self, vendor_name, invoice_number):
        q = self.s.query(db.Document).filter(
            db.Document.doc_type == "invoice",
            db.Document.status.in_(["auto_approved", "approved", "needs_review"]),
        )
        if self.doc_id:
            q = q.filter(db.Document.id != self.doc_id)
        for d in q.order_by(db.Document.id.desc()).limit(5000):
            data = d.final or d.extracted or {}
            if str(data.get("invoice_number") or "").strip().upper() == str(invoice_number).strip().upper() and \
                    fuzz.token_set_ratio(str(data.get("vendor_name") or "").lower(), vendor_name.lower()) >= 85:
                return d.id
        return None


# ------------------------------------------------------------------ confidence
def score_fields(data: dict, model_conf: dict[str, float], prior: float, words_by_page: list[list[dict]],
                 checks: list[dict], ocr_text: str) -> tuple[dict, dict]:
    """Per-field confidence and page location.

    confidence = model signal (token logprob, or a provider prior)
                 x grounding (is the value actually visible on the page?)
                 then adjusted by validation (failed checks cap it, strong passed checks floor it)
    """
    conf, boxes = {}, {}
    have_ocr = any(words_by_page)
    for path, val in flatten(data).items():
        if val is None or val == "":
            conf[path] = 0.0
            continue
        c = model_conf.get(path, prior)
        kind = field_kind(path)
        best = (0.0, None, 0)
        if have_ocr and kind != "currency":
            for pi, words in enumerate(words_by_page):
                sc, bb = locate(val, words, "text" if kind == "currency" else kind)
                if sc > best[0]:
                    best = (sc, bb, pi)
                if sc >= 0.99:
                    break
            if best[1] is not None and best[0] >= 0.6:
                boxes[path] = {"page": best[2], "bbox": [round(x, 4) for x in best[1]], "match": round(best[0], 3)}
            # quantities like '1' and vat rates appear everywhere / are often implicit: don't penalise
            if leaf_key(path) not in ("quantity", "vat_rate"):
                g = best[0]
                c *= 1.0 if g >= 0.9 else 0.92 if g >= 0.75 else 0.6
        elif have_ocr and kind == "currency":
            syms = CURRENCY_SYMBOLS.get(str(val).upper(), [str(val)])
            if not any(s in ocr_text for s in syms):
                c *= 0.8
        conf[path] = c
    for chk in checks:
        for f in chk["fields"]:
            if f not in conf:
                continue
            if not chk["passed"] and chk["severity"] == "error":
                conf[f] = min(conf[f], 0.5)
            elif not chk["passed"]:
                conf[f] *= 0.85
            elif chk["id"].split(":")[0] in STRONG_CHECKS and conf[f] > 0:
                conf[f] = max(conf[f], 0.97)
    return {k: round(min(v, 1.0), 4) for k, v in conf.items()}, boxes


def route(doc_type: str, type_conf: float, checks: list[dict], conf: dict, grounded: bool = True) -> tuple[str, list[str]]:
    s = get_settings()
    reasons = []
    if not grounded and s.require_grounding:
        # Without page text we cannot tell a read value from an invented one (see README,
        # failure walkthrough 2), so nothing goes straight through.
        reasons.append("no text layer or OCR to verify values against the page")
    if doc_type == "other":
        reasons.append("unknown document type")
    if type_conf < s.min_classify_confidence:
        reasons.append(f"classification confidence {type_conf:.2f} < {s.min_classify_confidence}")
    for e in errors(checks):
        reasons.append(f"check failed: {e['message']}")
    for f in CRITICAL.get(doc_type, []):
        c = conf.get(f, 0.0)
        if c < s.auto_approve_threshold:
            reasons.append(f"low confidence on {f} ({c:.2f})")
    if s.require_total_corroboration and doc_type in ("invoice", "receipt") and conf.get("total", 0) > 0:
        corroborated = any(c["passed"] and "total" in c["fields"] and c["id"].split(":")[0] in STRONG_CHECKS for c in checks)
        if not corroborated:
            reasons.append("total not corroborated by line items / subtotal + tax")
    for f in CRITICAL_IF_PRESENT.get(doc_type, []):
        c = conf.get(f)
        if c is not None and c > 0 and c < s.auto_approve_threshold:
            reasons.append(f"low confidence on {f} ({c:.2f})")
    return ("auto_approved" if not reasons else "needs_review"), reasons


# ------------------------------------------------------------------ cascade
def _tier_allowed(tier: ModelTier | None, idx: int, spent: float) -> bool:
    if tier is None or idx == 0:
        return True
    paid = tier.price_in > 0 or tier.price_out > 0 or tier.gpu_cost_per_hour > 0
    return not paid or spent < 0.9 * get_settings().monthly_budget_usd


def _log_spend(s, doc_id, stage, res: LLMResult):
    s.add(db.SpendLedger(document_id=doc_id, stage=stage, tier=res.tier or "-", model=res.model or "-",
                         tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_usd=res.cost_usd,
                         latency_ms=res.latency_ms))


def page_words(doc: db.Document, pages, hidden_out: list | None = None) -> tuple[list[list[dict]], str]:
    """Word boxes per page: the PDF text layer where there is one, Tesseract otherwise
    (retrying on cleaned-up copies of damaged pages). A page that cannot be read at all
    yields no words; it never fails the document."""
    pdf = []
    enhance = get_settings().enhance_pages
    if doc.mime == "application/pdf":
        try:
            pdf = pdf_text_words(Path(doc.stored_path).read_bytes(), len(pages))
        except Exception as e:  # noqa: BLE001  (a broken text layer is not a broken document)
            log.warning("doc %s: PDF text layer unreadable: %s", doc.id, e)
    elif doc.mime == "application/xml":  # e-invoice: words of the page rendered from the XML
        try:
            from .einvoice import read, render_pdf

            pdf = pdf_text_words(render_pdf(*read(Path(doc.stored_path).read_bytes())), len(pages))
        except Exception as e:  # noqa: BLE001  (a broken text layer is not a broken document)
            log.warning("doc %s: PDF text layer unreadable: %s", doc.id, e)
    out, sources = [], set()
    for i, p in enumerate(pages):
        if i < len(pdf) and len(pdf[i]) >= 5:
            # text the PDF hides from the eye is kept away from the model and from grounding
            visible, hidden = confirm_hidden(pdf[i], p)
            if hidden and hidden_out is not None:
                hidden_out.extend(hidden)
            out.append(visible)
            sources.add("pdf-text")
        elif ocr_available():
            try:
                words, version = ocr_words_robust(p, enhance)
            except Exception as e:  # noqa: BLE001
                log.warning("doc %s: OCR failed on page %d: %s", doc.id, i + 1, e)
                words, version = [], "original"
            out.append(words)
            sources.add("tesseract" if version == "original" else f"tesseract on {version} page")
        else:
            out.append([])
    return out, "+".join(sorted(sources)) or "none"


def _quality_note(pages) -> str:
    """Plain-language damage report for the audit log, e.g. "page 1: faded, stains"."""
    from .enhance import assess

    notes = []
    for i, p in enumerate(pages):
        try:
            issues = assess(p)["issues"]
        except Exception:  # noqa: BLE001
            continue
        if issues:
            notes.append(f"page {i + 1}: " + ", ".join(issues))
    return ("page quality " + "; ".join(notes)) if notes else ""


def _einvoice(doc: db.Document) -> tuple[str, str, dict] | None:
    """(format, source, fields) if the document is, or embeds, a structured e-invoice."""
    from . import einvoice

    data = Path(doc.stored_path).read_bytes()
    try:
        if doc.mime == "application/xml":
            fmt, fields = einvoice.read(data)
            return fmt, "xml", fields
        if doc.mime == "application/pdf" and (att := einvoice.from_pdf(data)):
            fmt, fields = einvoice.read(att[1])
            return fmt, f"embedded {att[0]}", fields
    except einvoice.EInvoiceError as e:
        log.warning("doc %s: e-invoice unreadable, falling back to extraction: %s", doc.id, e)
    return None


def _einvoice_agreement(fields: dict, words_by_page: list[list[dict]]) -> list[dict]:
    """ZUGFeRD / Factur-X: the embedded XML is what gets booked, the PDF is what a person
    sees. Both must show the same invoice number, total and IBAN."""
    from .validation import check

    out = []
    for f in ("invoice_number", "total", "vendor_iban"):
        v = fields.get(f)
        if v in (None, ""):
            continue
        score = max((locate(v, w, field_kind(f))[0] for w in words_by_page), default=0.0)
        if score < 0.75:
            out.append(check("einvoice_mismatch", [f], False, f"{f} {v} from the XML is not shown on the PDF page"))
    return out


def run_extraction(provider: Provider, s, doc_id, doc_type, type_conf, pages, words_by_page, ocr_text, qr=None,
                   hidden_text: str = "", ei_result: LLMResult | None = None, extra_checks: list | None = None):
    """Try tiers cheapest-first; stop at the first result that would go straight through.
    Escalation only happens for the hard documents, which is what keeps cost/doc low."""
    lookup = DBLookup(s, doc_id)
    best = None
    tried = 0
    last_error: Exception | None = None
    tot = {"tin": 0, "tout": 0, "cost": 0.0}
    for idx, tier in enumerate(provider.tiers()):
        if not _tier_allowed(tier, idx, db.month_spend(s)):
            log.info("doc %s: budget guard stopped escalation at tier %d", doc_id, idx)
            break
        tried += 1
        try:
            res = ei_result if ei_result is not None else provider.extract(tier, doc_type, pages, ocr_text)
        except Exception as e:  # noqa: BLE001
            # A garbled page can make a model return broken JSON or time out. That is a
            # reason to try the next tier, not to fail the document.
            log.warning("doc %s: tier %d extraction failed: %s", doc_id, idx, e)
            last_error = e
            continue
        _log_spend(s, doc_id, "extract", res)
        tot["tin"] += res.tokens_in
        tot["tout"] += res.tokens_out
        tot["cost"] += res.cost_usd
        checks = validate(doc_type, res.data, lookup, get_settings().amount_tolerance, qr=qr, page_text=ocr_text,
                          hidden_text=hidden_text) + (extra_checks or [])
        conf, boxes = score_fields(res.data, res.field_conf, provider.prior_confidence(), words_by_page, checks, ocr_text)
        status, reasons = route(doc_type, type_conf, checks, conf, grounded=any(words_by_page))
        cand = (len(errors(checks)), len(reasons), res, checks, conf, boxes, status, reasons)
        if best is None or cand[:2] < best[:2]:
            best = cand
        if status == "auto_approved" or ei_result is not None:  # an e-invoice reads the same every time
            break
    if best is None:
        raise last_error or RuntimeError("no extraction tier was allowed to run (budget guard)")
    _, _, res, checks, conf, boxes, status, reasons = best
    return res, checks, conf, boxes, status, reasons, tried, tot


def process_document(doc_id: int) -> str:
    provider = get_provider()
    t0 = time.perf_counter()
    with db.session() as s:
        doc = s.get(db.Document, doc_id)
        if doc is None:
            return "missing"
        doc.status = "processing"
        s.flush()
        try:
            pages = load_pages(doc.page_images)
            hidden: list[dict] = []
            words_by_page, text_source = page_words(doc, pages, hidden)
            hidden_text = " ".join(w["t"] for w in hidden)
            doc.hidden_text = hidden_text or None
            ocr_text = "\n\n".join(words_to_text(w) for w in words_by_page)
            qr = decode_payment_qr(pages, enhance=get_settings().enhance_pages)
            quality = _quality_note(pages)
            doc.payment_qr = qr
            doc.ocr_text = ocr_text
            words_path = get_settings().data_dir / "pages" / f"{doc_id}_words.json"
            words_path.write_text(json.dumps(words_by_page), encoding="utf-8")

            ei = _einvoice(doc)
            ei_result, extra = None, []
            if ei:  # structured e-invoice: read the XML, no model call
                fmt, source, fields = ei
                doc.einvoice = {"format": fmt, "source": source}
                data = REGISTRY["invoice"].model_validate(fields).model_dump()
                ei_result = LLMResult(data=data, raw="", field_conf={k: 1.0 for k in flatten(data)},
                                      model=f"e-invoice ({fmt})", tier="e-invoice")
                if doc.mime == "application/pdf":
                    extra = _einvoice_agreement(data, words_by_page)
                doc_type, type_conf, cres = "invoice", 1.0, None
            else:
                doc_type, type_conf, cres = provider.classify(pages, ocr_text)
            if cres is not None:
                _log_spend(s, doc_id, "classify", cres)
            doc.doc_type, doc.doc_type_confidence = doc_type, round(type_conf, 3)

            res, checks, conf, boxes, status, reasons, tried, tot = run_extraction(
                provider, s, doc_id, doc_type, type_conf, pages, words_by_page, ocr_text, qr, hidden_text, ei_result, extra)

            doc.extracted = res.data
            doc.field_confidence = conf
            doc.field_boxes = boxes
            doc.validation = checks
            doc.status = status
            doc.routing_reason = "; ".join(reasons) if reasons else "all checks passed, confident"
            doc.model_used = res.model
            doc.tiers_tried = tried
            doc.tokens_in = tot["tin"] + (cres.tokens_in if cres else 0)
            doc.tokens_out = tot["tout"] + (cres.tokens_out if cres else 0)
            doc.cost_usd = round(tot["cost"] + (cres.cost_usd if cres else 0.0), 6)
            if status == "auto_approved":
                doc.final = res.data
            db.log_event(s, doc_id, "processed",
                         f"{doc_type} -> {status} via {res.model} ({tried} tier(s), text: {text_source}"
                         + (f", payment QR: {qr['format']}" if qr else "")
                         + (f", e-invoice: {ei[0]} ({ei[1]})" if ei else "") + (f", {quality}" if quality else "")
                         + f"): {doc.routing_reason}")
        except Exception as e:  # noqa: BLE001
            log.exception("doc %s failed", doc_id)
            doc.status = "failed"
            doc.error = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}"
            db.log_event(s, doc_id, "failed", f"{type(e).__name__}: {e}")
        doc.latency_ms = int((time.perf_counter() - t0) * 1000)
        doc.processed_at = db.utcnow()
        status = doc.status
    if status == "auto_approved":
        export_document(doc_id)
    return status
