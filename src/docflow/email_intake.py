"""IMAP poller: every attachment on an unseen mail becomes a document.

Run: `uv run docflow-email` (or the `email` service in docker-compose). Point it at a
dedicated mailbox such as invoices@yourcompany.com; vendors keep emailing as they do today.
"""
from __future__ import annotations

import email
import imaplib
import logging
import time
from email.message import Message

from . import db
from .config import get_settings
from .intake import SUPPORTED
from .service import DuplicateFile, ingest

log = logging.getLogger("docflow.email")


def attachments(msg: Message) -> list[tuple[str, bytes]]:
    out = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        fn = part.get_filename()
        if not fn:
            continue
        ext = "." + fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
        if ext in SUPPORTED:
            data = part.get_payload(decode=True)
            if data and len(data) > 2048:  # skip logos / signature images
                out.append((fn, data))
    return out


def poll_once() -> int:
    s = get_settings()
    n = 0
    with imaplib.IMAP4_SSL(s.imap_host) as M:
        M.login(s.imap_user, s.imap_password)
        M.select(s.imap_folder)
        _, ids = M.search(None, "UNSEEN")
        for mid in ids[0].split():
            _, parts = M.fetch(mid, "(RFC822)")
            msg = email.message_from_bytes(parts[0][1])
            for fn, data in attachments(msg):
                try:
                    doc_id = ingest(fn, data, source="email")
                    n += 1
                    log.info("ingested %s from %s as #%s", fn, msg.get("From"), doc_id)
                except DuplicateFile as d:
                    log.info("skip duplicate %s (doc #%s)", fn, d.doc_id)
                except ValueError as e:
                    log.warning("skip %s: %s", fn, e)
            M.store(mid, "+FLAGS", "\\Seen")
    return n


def main():
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    s = get_settings()
    if not s.imap_host:
        raise SystemExit("set DOCFLOW_IMAP_HOST / _USER / _PASSWORD")
    while True:
        try:
            poll_once()
        except Exception:  # noqa: BLE001
            log.exception("poll failed")
        time.sleep(s.imap_poll_s)
