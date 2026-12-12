"""Ingest + queue. Redis/RQ in production; an in-process thread pool when no Redis is set."""
from __future__ import annotations

import logging
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import db
from .config import get_settings
from .intake import SUPPORTED, guess_mime, sha256, store_original, store_pages, to_pages

log = logging.getLogger("docflow.service")
_pool: ThreadPoolExecutor | None = None


class DuplicateFile(Exception):
    def __init__(self, doc_id):
        self.doc_id = doc_id


def ingest(filename: str, data: bytes, source: str = "upload", enqueue_now: bool = True, allow_duplicate=False) -> int:
    if Path(filename).suffix.lower() not in SUPPORTED and data[:4] != b"%PDF":  # .xml: e-invoices
        raise ValueError(f"unsupported file type: {filename}")
    h = sha256(data)
    mime = guess_mime(filename, data)
    pages = to_pages(data, mime)  # fail fast on corrupt files, before anything is stored
    with db.session() as s:
        if not allow_duplicate:
            ex = s.query(db.Document).filter(db.Document.sha256 == h, db.Document.status != "rejected").first()
            if ex:
                raise DuplicateFile(ex.id)
        doc = db.Document(filename=filename, sha256=h, mime=mime, source=source, stored_path="")
        s.add(doc)
        s.flush()
        doc.stored_path = str(store_original(doc.id, filename, data))
        doc.page_images, doc.page_sizes = store_pages(doc.id, pages)
        doc_id = doc.id
        db.log_event(s, doc_id, "received", f"{source}: {filename} ({len(pages)} page(s), sha256 {h[:12]})")
    if enqueue_now:
        enqueue(doc_id)
    return doc_id


def _run(doc_id: int):
    from .pipeline import process_document

    status = process_document(doc_id)
    rate = get_settings().audit_rate
    if status == "auto_approved" and rate > 0 and random.random() < rate:
        with db.session() as s:
            d = s.get(db.Document, doc_id)
            d.status, d.audit = "needs_review", True
            d.routing_reason = "random QA audit of an auto-approved document"
            db.log_event(s, doc_id, "qa_audit", "auto-approved document sampled for human QA")
    return status


def enqueue(doc_id: int):
    global _pool
    url = get_settings().redis_url
    if url:
        from redis import Redis
        from rq import Queue

        Queue("docflow", connection=Redis.from_url(url)).enqueue(
            "docflow.service._run", doc_id, job_timeout=900, result_ttl=3600)
    else:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="docflow")
        _pool.submit(_safe_run, doc_id)


def _safe_run(doc_id):
    try:
        _run(doc_id)
    except Exception:  # noqa: BLE001
        log.exception("processing %s failed", doc_id)


def queue_depth() -> int | None:
    url = get_settings().redis_url
    if not url:
        return None
    from redis import Redis
    from rq import Queue

    return len(Queue("docflow", connection=Redis.from_url(url)))
