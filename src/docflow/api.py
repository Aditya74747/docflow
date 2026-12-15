from __future__ import annotations

import csv
import datetime as dt
import hmac
import io
import logging
import re
import statistics
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from . import db, einvoice, payplan, rules
from .config import get_settings
from .export import export_document, flat_rows, payload
from .pipeline import DBLookup, flatten
from .schemas import CRITICAL, CRITICAL_IF_PRESENT, DOC_TYPES, REGISTRY, field_order
from .service import DuplicateFile, enqueue, ingest, queue_depth
from .validation import validate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    yield


app = FastAPI(title="Docflow", version="0.4.0", description="VLM document extraction with validation and human review",
              lifespan=lifespan)
STATIC = Path(__file__).parent / "static"
OPEN_PATHS = {"/api/health"}


@app.middleware("http")
async def api_key_guard(request: Request, call_next):
    """Optional shared-key auth for /api/* (DOCFLOW_API_KEY). The UI itself is static and public."""
    key = get_settings().api_key
    path = request.url.path
    if key and path.startswith("/api/") and path not in OPEN_PATHS:
        auth = request.headers.get("authorization", "")
        given = (request.headers.get("x-api-key") or (auth[7:] if auth.lower().startswith("bearer ") else "")
                 or request.cookies.get("docflow_key") or "")
        if not hmac.compare_digest(given.encode(), key.encode()):
            return JSONResponse({"detail": "missing or invalid API key"}, status_code=401)
    return await call_next(request)


def _event(e: db.Event) -> dict:
    return {"id": e.id, "document_id": e.document_id, "at": e.at.isoformat() if e.at else None,
            "actor": e.actor, "action": e.action, "detail": e.detail}


def _attention(d: db.Document) -> list[dict]:
    if d.status not in ("needs_review",) and not (d.status == "failed"):
        return []
    if d.status == "failed":
        return [{"code": "failed", "severity": "check", "title": {"en": "Processing failed", "de": "Verarbeitung fehlgeschlagen"},
                 "action": {"en": "Re-run the document. If it fails again, check the file.",
                            "de": "Dokument erneut verarbeiten. Schlägt es wieder fehl, die Datei prüfen."},
                 "detail": (d.error or "").splitlines()[0] if d.error else "", "fields": []}]
    return rules.explain(d.validation or [], d.routing_reason)


def _summary(d: db.Document) -> dict:
    data = d.final or d.extracted or {}
    att = _attention(d)
    return {
        "why": ({"title": att[0]["title"], "severity": att[0]["severity"], "more": len(att) - 1} if att else None),
        "einvoice": d.einvoice,
        "id": d.id, "filename": d.filename, "status": d.status, "doc_type": d.doc_type, "source": d.source,
        "vendor": data.get("vendor_name"), "total": data.get("total"), "currency": data.get("currency"),
        "number": data.get("invoice_number") or data.get("po_number") or data.get("delivery_note_number"),
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "routing_reason": d.routing_reason, "cost_usd": d.cost_usd, "latency_ms": d.latency_ms,
        "model": d.model_used, "audit": d.audit, "due_date": data.get("due_date"),
        "paid_at": d.paid_at.isoformat() if d.paid_at else None,
        "failed_checks": sum(1 for c in (d.validation or []) if not c["passed"] and c["severity"] == "error"),
    }


# ------------------------------------------------------------------ documents
@app.post("/api/documents")
async def upload(files: list[UploadFile] = File(...)):
    out = []
    for f in files:
        data = await f.read()
        try:
            out.append({"filename": f.filename, "id": ingest(f.filename or "upload", data, "upload"), "status": "queued"})
        except DuplicateFile as e:
            out.append({"filename": f.filename, "id": e.doc_id, "status": "duplicate"})
        except Exception as e:  # noqa: BLE001
            out.append({"filename": f.filename, "id": None, "status": "error", "error": str(e)})
    return out


@app.get("/api/documents")
def list_docs(status: str | None = None, q: str | None = None, limit: int = 100, offset: int = 0):
    with db.session() as s:
        qry = s.query(db.Document)
        if status:
            qry = qry.filter(db.Document.status.in_(status.split(",")))
        if q:
            qry = qry.filter(db.Document.filename.ilike(f"%{q}%"))
        total = qry.count()
        docs = qry.order_by(db.Document.id.desc()).offset(offset).limit(limit).all()
        return {"total": total, "items": [_summary(d) for d in docs]}


@app.get("/api/documents/{doc_id}")
def get_doc(doc_id: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        nxt = s.query(db.Document.id).filter(db.Document.status == "needs_review", db.Document.id != doc_id) \
            .order_by(db.Document.id).first()
        return {
            **_summary(d),
            "pages": len(d.page_images or []), "page_sizes": d.page_sizes,
            "doc_type_confidence": d.doc_type_confidence,
            "extracted": d.extracted, "final": d.final, "field_confidence": d.field_confidence or {},
            "field_boxes": d.field_boxes or {}, "validation": d.validation or [], "error": d.error,
            "tokens_in": d.tokens_in, "tokens_out": d.tokens_out, "tiers_tried": d.tiers_tried,
            "reviewer": d.reviewer, "corrections": [{"field": c.field_path, "from": c.predicted, "to": c.corrected} for c in d.corrections],
            "next_review_id": nxt[0] if nxt else None,
            "payment_qr": d.payment_qr,
            "attention": _attention(d),
            "hidden_text": d.hidden_text,
            "events": [_event(e) for e in s.query(db.Event).filter(db.Event.document_id == doc_id).order_by(db.Event.id)],
        }


@app.get("/api/documents/{doc_id}/pages/{n}")
def page_image(doc_id: int, n: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d or n >= len(d.page_images or []):
            raise HTTPException(404)
        return FileResponse(get_settings().data_dir / "pages" / d.page_images[n], media_type="image/png")


@app.get("/api/documents/{doc_id}/xrechnung.xml")
def xrechnung(doc_id: int):
    """The approved invoice as XRechnung 3.0 (UBL), for ERPs that import e-invoices."""
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        if d.doc_type != "invoice" or not (d.final or d.extracted):
            raise HTTPException(400, "only invoices can be exported as XRechnung")
        if d.status not in ("approved", "auto_approved"):
            raise HTTPException(409, "approve the invoice first")
        xml = einvoice.to_xrechnung(d.final or d.extracted)
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", f"xrechnung_{(d.final or d.extracted).get('invoice_number') or d.id}") + ".xml"
    return PlainTextResponse(xml, media_type="application/xml", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/rules")
def rulebook():
    """Every check in plain language (English and German), with what to do next."""
    return rules.catalogue()


@app.get("/api/documents/{doc_id}/original")
def original(doc_id: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        return FileResponse(d.stored_path, media_type=d.mime, filename=d.filename)


class ValidateBody(BaseModel):
    doc_type: str
    data: dict


@app.post("/api/documents/{doc_id}/validate")
def revalidate(doc_id: int, body: ValidateBody):
    """Live re-validation while the reviewer edits."""
    if body.doc_type not in REGISTRY:
        raise HTTPException(400, "unknown doc_type")
    data = REGISTRY[body.doc_type].model_validate(body.data).model_dump()
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        qr = d.payment_qr if d else None
        return {"validation": validate(body.doc_type, data, DBLookup(s, doc_id), get_settings().amount_tolerance, qr=qr,
                                       page_text=d.ocr_text if d else None, hidden_text=d.hidden_text if d else None)}


class ReviewBody(BaseModel):
    action: str  # approve | reject
    doc_type: str
    data: dict | None = None
    reviewer: str = "reviewer"
    seconds: float | None = None


def _s(v):
    return None if v is None else str(v)


@app.post("/api/documents/{doc_id}/review")
def review(doc_id: int, body: ReviewBody):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        if body.action == "reject":
            d.status, d.reviewer, d.reviewed_at, d.review_seconds = "rejected", body.reviewer, db.utcnow(), body.seconds
            db.log_event(s, doc_id, "rejected", None, actor=body.reviewer)
            return {"status": d.status}
        if body.doc_type not in REGISTRY:
            raise HTTPException(400, "unknown doc_type")
        final = REGISTRY[body.doc_type].model_validate(body.data or {}).model_dump()
        before = flatten(d.extracted or {}) if body.doc_type == d.doc_type else {}
        after = flatten(final)
        s.query(db.Correction).filter(db.Correction.document_id == d.id).delete()
        if body.doc_type != d.doc_type:
            s.add(db.Correction(document_id=d.id, doc_type=body.doc_type, field_path="__doc_type__",
                                predicted=d.doc_type, corrected=body.doc_type, model_used=d.model_used,
                                model_confidence=d.doc_type_confidence))
        conf = d.field_confidence or {}
        changed = []
        for path in sorted(set(before) | set(after)):
            a, b = before.get(path), after.get(path)
            if _norm(a) != _norm(b):
                changed.append(path)
                s.add(db.Correction(document_id=d.id, doc_type=body.doc_type, field_path=path, predicted=_s(a),
                                    corrected=_s(b), model_confidence=conf.get(path), model_used=d.model_used))
        d.doc_type, d.final, d.status = body.doc_type, final, "approved"
        d.validation = validate(body.doc_type, final, DBLookup(s, doc_id), get_settings().amount_tolerance, qr=d.payment_qr,
                                page_text=d.ocr_text, hidden_text=d.hidden_text)
        d.reviewer, d.reviewed_at, d.review_seconds = body.reviewer, db.utcnow(), body.seconds
        failing = [c["id"] for c in d.validation if not c["passed"] and c["severity"] == "error"]
        db.log_event(s, doc_id, "approved",
                     (f"{len(changed)} field(s) corrected: {', '.join(changed[:8])}" if changed else "no corrections")
                     + (f"; approved despite failing checks: {', '.join(failing)}" if failing else ""),
                     actor=body.reviewer)
    export_document(doc_id)
    return {"status": "approved"}


def _norm(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    try:
        return round(float(str(v)), 2)
    except ValueError:
        return re.sub(r"\s+", " ", str(v)).strip()


@app.post("/api/documents/{doc_id}/reprocess")
def reprocess(doc_id: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        d.status, d.final, d.error = "queued", None, None
        db.log_event(s, doc_id, "reprocess", None)
    enqueue(doc_id)
    return {"status": "queued"}


@app.delete("/api/documents/{doc_id}")
def delete_doc(doc_id: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if d:
            db.log_event(s, doc_id, "deleted", d.filename)
            s.delete(d)
    return {"ok": True}


@app.get("/api/review/next")
def next_review():
    with db.session() as s:
        d = s.query(db.Document.id).filter(db.Document.status == "needs_review").order_by(db.Document.id).first()
        return {"id": d[0] if d else None}


# ------------------------------------------------------------------ schemas / config
@app.get("/api/schemas")
def schemas():
    out = {}
    for t, m in REGISTRY.items():
        fields = {}
        for name, f in m.model_fields.items():
            ann = str(f.annotation)
            if name == "line_items":
                item = m.model_fields["line_items"].annotation.__args__[0]
                fields[name] = {"kind": "list", "columns": list(item.model_fields.keys())}
            else:
                fields[name] = {"kind": "number" if "float" in ann else "text", "description": f.description}
        out[t] = {"order": field_order(t), "fields": fields, "critical": CRITICAL.get(t, [])}
    return {"types": DOC_TYPES, "schemas": out}


@app.get("/api/config")
def config():
    st = get_settings()
    with db.session() as s:
        spent = db.month_spend(s)
    return {
        "provider": st.provider,
        "tiers": [{"name": t.name, "model": t.model, "base_url": re.sub(r"//[^@/]*@", "//", t.base_url)} for t in st.tiers],
        "classifier": st.classifier_tier.model,
        "auto_approve_threshold": st.auto_approve_threshold, "audit_rate": st.audit_rate,
        "monthly_budget_usd": st.monthly_budget_usd, "month_spend_usd": round(spent, 4),
        "queue": "redis" if st.redis_url else "in-process", "queue_depth": queue_depth(),
        "webhook": bool(st.webhook_url),
        "auth": bool(st.api_key),
        "require_grounding": st.require_grounding,
    }


# ------------------------------------------------------------------ purchase orders
class POBody(BaseModel):
    po_number: str
    vendor_name: str
    amount_total: float
    currency: str = "EUR"
    vendor_vat_id: str | None = None
    status: str = "open"


@app.get("/api/pos")
def list_pos():
    with db.session() as s:
        return [{"id": p.id, "po_number": p.po_number, "vendor_name": p.vendor_name, "amount_total": p.amount_total,
                 "currency": p.currency, "status": p.status} for p in s.query(db.PurchaseOrder).order_by(db.PurchaseOrder.id)]


@app.post("/api/pos")
def add_po(body: POBody):
    with db.session() as s:
        if s.query(db.PurchaseOrder).filter_by(po_number=body.po_number).first():
            raise HTTPException(409, "PO exists")
        s.add(db.PurchaseOrder(**body.model_dump()))
    return {"ok": True}


@app.delete("/api/pos/{po_id}")
def del_po(po_id: int):
    with db.session() as s:
        p = s.get(db.PurchaseOrder, po_id)
        if p:
            s.delete(p)
    return {"ok": True}


# ------------------------------------------------------------------ vendor master
class VendorBody(BaseModel):
    name: str
    vat_id: str | None = None
    iban: str | None = None
    erp_id: str | None = None
    blocked: bool = False


@app.get("/api/vendors")
def list_vendors():
    with db.session() as s:
        return [{"id": v.id, "name": v.name, "vat_id": v.vat_id, "iban": v.iban, "erp_id": v.erp_id, "blocked": bool(v.blocked)}
                for v in s.query(db.Vendor).order_by(db.Vendor.name)]


class BlockBody(BaseModel):
    blocked: bool


@app.post("/api/vendors/{vid}/block")
def block_vendor(vid: int, body: BlockBody):
    with db.session() as s:
        v = s.get(db.Vendor, vid)
        if not v:
            raise HTTPException(404)
        v.blocked = body.blocked
        db.log_event(s, None, "vendor_blocked" if body.blocked else "vendor_unblocked", v.name)
    return {"ok": True}


@app.post("/api/vendors")
def add_vendor(body: VendorBody):
    with db.session() as s:
        s.add(db.Vendor(**{k: (v.replace(" ", "").upper() if k == "iban" and v else v) for k, v in body.model_dump().items()}))
    return {"ok": True}


@app.delete("/api/vendors/{vid}")
def del_vendor(vid: int):
    with db.session() as s:
        v = s.get(db.Vendor, vid)
        if v:
            s.delete(v)
    return {"ok": True}


# ------------------------------------------------------------------ export
DONE = ["auto_approved", "approved"]


@app.get("/api/export.json")
def export_json(since: dt.datetime | None = None):
    with db.session() as s:
        q = s.query(db.Document).filter(db.Document.status.in_(DONE))
        if since:
            q = q.filter(db.Document.processed_at >= since)
        return [payload(d) for d in q.order_by(db.Document.id)]


@app.get("/api/export.csv")
def export_csv(since: dt.datetime | None = None, doc_type: str = "invoice"):
    with db.session() as s:
        q = s.query(db.Document).filter(db.Document.status.in_(DONE), db.Document.doc_type == doc_type)
        if since:
            q = q.filter(db.Document.processed_at >= since)
        rows = [r for d in q.order_by(db.Document.id) for r in flat_rows(d)]
    buf = io.StringIO()
    if rows:
        cols = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=docflow_{doc_type}.csv"})


@app.get("/api/training/export.jsonl", response_class=PlainTextResponse)
def training_export(include_auto: bool = False):
    import json

    from .training import build_records

    with db.session() as s:
        recs = build_records(s, include_auto=include_auto)
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in recs)


# ------------------------------------------------------------------ metrics
def _pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


@app.get("/api/metrics")
def metrics(days: int = Query(30, ge=1, le=365)):
    since = db.utcnow() - dt.timedelta(days=days)
    st = get_settings()
    with db.session() as s:
        docs = s.query(db.Document).options(selectinload(db.Document.corrections)) \
            .filter(db.Document.created_at >= since).all()
        corr = s.query(db.Correction).join(db.Document).filter(db.Document.created_at >= since).all()
        spent = db.month_spend(s)
        by_tier = s.query(db.SpendLedger.tier, func.count(), func.sum(db.SpendLedger.cost_usd)) \
            .filter(db.SpendLedger.created_at >= since, db.SpendLedger.stage == "extract") \
            .group_by(db.SpendLedger.tier).all()

    status = Counter(d.status for d in docs)
    processed = [d for d in docs if d.status not in ("queued", "processing")]
    # straight-through = auto-approved without a human, plus audited ones that the auditor didn't change
    audited = [d for d in processed if d.audit and d.status in ("approved", "rejected")]
    # an audit passes when no *critical* field had to be corrected (filling an empty
    # customer_name is not an error in what was auto-posted)
    def _crit(d):
        return set(CRITICAL.get(d.doc_type, [])) | set(CRITICAL_IF_PRESENT.get(d.doc_type, [])) | {"__doc_type__"}

    audit_clean = [d for d in audited if d.status == "approved" and not any(c.field_path in _crit(d) for c in d.corrections)]
    stp = [d for d in processed if d.status == "auto_approved"] + [d for d in processed if d.audit]
    stp_rate = len(stp) / len(processed) if processed else None

    # field accuracy, measured on human-reviewed documents (the only ones with ground truth)
    reviewed = [d for d in processed if d.status == "approved" and d.extracted]
    corrected = defaultdict(int)
    for c in corr:
        corrected[re.sub(r"\[\d+\]", "[]", c.field_path)] += 1
    seen = defaultdict(int)
    for d in reviewed:
        for p, v in flatten(d.final or {}).items():
            if v not in (None, ""):
                seen[re.sub(r"\[\d+\]", "[]", p)] += 1
    field_acc = sorted(
        [{"field": f, "n": n, "corrected": corrected.get(f, 0), "accuracy": round(1 - min(corrected.get(f, 0), n) / n, 4)}
         for f, n in seen.items() if n],
        key=lambda r: (r["accuracy"], -r["n"]),
    )

    lat = [d.latency_ms for d in processed if d.latency_ms]
    rev = [d.review_seconds for d in processed if d.review_seconds]
    costs = [d.cost_usd for d in processed]
    daily = defaultdict(lambda: {"docs": 0, "auto": 0, "cost": 0.0, "review": 0})
    for d in processed:
        k = d.created_at.date().isoformat()
        daily[k]["docs"] += 1
        daily[k]["auto"] += d.status == "auto_approved" or d.audit
        daily[k]["review"] += d.status in ("needs_review", "approved", "rejected") and not d.audit
        daily[k]["cost"] += d.cost_usd
    series = [{"date": k, **v, "stp": v["auto"] / v["docs"] if v["docs"] else 0} for k, v in sorted(daily.items())]
    checks = Counter()
    for d in processed:
        for c in d.validation or []:
            if not c["passed"] and c["severity"] == "error":
                checks[rules.rule_code(c["id"])] += 1
    review_minutes = sum(rev) / 60 if rev else 0
    # hours saved vs fully manual keying: assume a baseline minutes/doc (configurable in UI)
    return {
        "window_days": days,
        "counts": dict(status),
        "total": len(docs),
        "processed": len(processed),
        "stp_rate": stp_rate,
        "audited": len(audited),
        "audit_clean_rate": (len(audit_clean) / len(audited)) if audited else None,
        "field_accuracy": field_acc,
        "reviewed_docs": len(reviewed),
        "latency_ms": {"p50": _pct(lat, 50), "p95": _pct(lat, 95), "mean": statistics.mean(lat) if lat else None},
        "review_seconds": {"p50": _pct(rev, 50), "mean": statistics.mean(rev) if rev else None, "total_minutes": review_minutes},
        "cost": {"per_doc": statistics.mean(costs) if costs else 0, "per_1000": (statistics.mean(costs) * 1000) if costs else 0,
                 "window_total": sum(costs), "month_spend": spent, "monthly_budget": st.monthly_budget_usd},
        "by_type": dict(Counter(d.doc_type for d in processed)),
        "by_tier": [{"tier": t, "calls": n, "cost": float(c or 0)} for t, n, c in by_tier],
        "failed_checks": checks.most_common(10),
        "failed_check_titles": {k: rules.RULES.get(k, rules.RULES["other"])[1:3] for k in checks},
        "series": series,
    }


# ------------------------------------------------------------------ payments
class InflowBody(BaseModel):
    date: dt.date
    amount: float


class CashBody(BaseModel):
    opening: float = 0.0
    inflows: list[InflowBody] = []


class PlanBody(BaseModel):
    start: dt.date | None = None
    horizon_days: int = 14
    cash: dict[str, CashBody] = {}
    priority: list[int] = []


def _payable(s) -> list[db.Document]:
    return s.query(db.Document).filter(db.Document.status.in_(DONE), db.Document.doc_type == "invoice",
                                       db.Document.paid_at.is_(None)).order_by(db.Document.id).all()


@app.post("/api/payplan")
def payment_plan(body: PlanBody):
    """Schedule approved, unpaid invoices against the cash available (see payplan.py)."""
    start = body.start or dt.date.today()
    bills, unplanned = [], []
    prio = set(body.priority)
    with db.session() as s:
        for d in _payable(s):
            f = d.final or {}
            base = {"id": d.id, "vendor": f.get("vendor_name"), "number": f.get("invoice_number"),
                    "currency": (f.get("currency") or "").upper() or None, "amount": f.get("total")}
            due = None
            try:
                due = dt.date.fromisoformat(f["due_date"]) if f.get("due_date") else None
            except ValueError:
                pass
            if not base["currency"] or not base["amount"] or base["amount"] <= 0:
                unplanned.append({**base, "reason": "no currency or positive total"})
            elif due is None:
                unplanned.append({**base, "reason": "no due date: confirm the payment terms first"})
            else:
                bills.append(payplan.Bill(id=d.id, vendor=base["vendor"], number=base["number"], currency=base["currency"],
                                          amount=float(base["amount"]), due=due, priority=d.id in prio))
    cash = {c.upper(): payplan.Cash(v.opening, [(i.date, i.amount) for i in v.inflows]) for c, v in body.cash.items()}
    return {**payplan.plan(bills, cash, start, body.horizon_days), "unplanned": unplanned}


class PaidBody(BaseModel):
    ids: list[int]
    paid_on: dt.date | None = None
    reviewer: str = "reviewer"


@app.post("/api/payments/mark-paid")
def mark_paid(body: PaidBody):
    when = dt.datetime.combine(body.paid_on or dt.date.today(), dt.time(12), tzinfo=dt.UTC)
    done = []
    with db.session() as s:
        for d in s.query(db.Document).filter(db.Document.id.in_(body.ids), db.Document.status.in_(DONE)):
            if d.paid_at is None:
                d.paid_at = when
                f = d.final or {}
                db.log_event(s, d.id, "paid", f"{f.get('currency')} {f.get('total')} on {when.date()}", actor=body.reviewer)
                done.append(d.id)
    return {"paid": done}


@app.post("/api/payments/{doc_id}/unpay")
def unmark_paid(doc_id: int):
    with db.session() as s:
        d = s.get(db.Document, doc_id)
        if not d:
            raise HTTPException(404)
        if d.paid_at:
            d.paid_at = None
            db.log_event(s, doc_id, "unpaid", "payment mark removed")
    return {"ok": True}


# ------------------------------------------------------------------ audit log
@app.get("/api/events")
def events(limit: int = Query(200, ge=1, le=2000), document_id: int | None = None, action: str | None = None):
    with db.session() as s:
        q = s.query(db.Event)
        if document_id is not None:
            q = q.filter(db.Event.document_id == document_id)
        if action:
            q = q.filter(db.Event.action.in_(action.split(",")))
        return [_event(e) for e in q.order_by(db.Event.id.desc()).limit(limit)]


@app.post("/api/demo/seed")
def demo_seed(n: int = Query(8, ge=1, le=50)):
    """Seed demo POs and synthetic invoices (runs in the background)."""
    import threading

    from .cli import seed

    threading.Thread(target=seed, args=(n, 0.4), daemon=True).start()
    return {"ok": True}


@app.get("/api/health")
def health():
    return {"ok": True}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")


@app.exception_handler(ValueError)
async def _ve(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)
