"""ERP hand-off. Approved documents become one canonical JSON payload.

Push: POST to DOCFLOW_WEBHOOK_URL (signed with HMAC-SHA256 in X-Docflow-Signature) —
plug that into an n8n/Make flow, an SAP CPI iFlow, a Dynamics/NetSuite connector, or your
own middleware. Pull: GET /api/export.csv or /api/export.json?since=... for batch imports.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

import httpx

from . import db
from .config import get_settings

log = logging.getLogger("docflow.export")


def payload(doc: db.Document) -> dict:
    return {
        "docflow_id": doc.id,
        "doc_type": doc.doc_type,
        "status": doc.status,
        "source_file": doc.filename,
        "sha256": doc.sha256,
        "data": doc.final,
        "review": {
            "auto_approved": doc.status == "auto_approved",
            "reviewer": doc.reviewer,
            "corrected_fields": [c.field_path for c in doc.corrections],
        },
        "payment_qr": doc.payment_qr,
        "paid_at": doc.paid_at.isoformat() if doc.paid_at else None,
        "model": doc.model_used,
        "processed_at": doc.processed_at.isoformat() if doc.processed_at else None,
    }


def export_document(doc_id: int) -> bool:
    s = get_settings()
    with db.session() as ses:
        doc = ses.get(db.Document, doc_id)
        if doc is None or doc.final is None:
            return False
        body = json.dumps(payload(doc), default=str).encode()
        if s.webhook_url:
            headers = {"Content-Type": "application/json"}
            if s.webhook_secret:
                headers["X-Docflow-Signature"] = hmac.new(s.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
            try:
                r = httpx.post(s.webhook_url, content=body, headers=headers, timeout=15)
                r.raise_for_status()
            except httpx.HTTPError as e:
                log.warning("webhook for doc %s failed: %s", doc_id, e)
                return False
        doc.exported_at = db.utcnow()
        db.log_event(ses, doc_id, "exported", "webhook" if s.webhook_url else "available for pull export")
    return True


def flat_rows(doc: db.Document) -> list[dict]:
    """One CSV row per line item (header fields repeated) — the shape most ERP import tools want."""
    d = doc.final or {}
    header = {k: v for k, v in d.items() if not isinstance(v, list)}
    base = {"docflow_id": doc.id, "doc_type": doc.doc_type, "status": doc.status, **header}
    lines = d.get("line_items") or [{}]
    return [{**base, **{f"line_{k}": v for k, v in li.items()}, "line_no": i + 1} for i, li in enumerate(lines)]
