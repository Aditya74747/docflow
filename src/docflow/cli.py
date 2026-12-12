"""`docflow` command: serve | worker | seed | process."""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import random
from pathlib import Path

from . import db
from .config import get_settings

DEMO_POS = [
    ("PO-4500012", "Müller Bürotechnik GmbH", 25000.0, "EUR"),
    ("PO-4500013", "Nordwind Logistik AG", 30000.0, "EUR"),
    ("PO-4500014", "Brightline Office Supplies Ltd", 28000.0, "GBP"),
    ("PO-4500015", "Kestrel Engineering Ltd", 40000.0, "GBP"),
    ("PO-4500016", "Van der Berg Techniek B.V.", 26000.0, "EUR"),
    ("PO-4500017", "Acme Industrial Parts Inc.", 35000.0, "USD"),
]


def seed(n: int, photos: float):
    from .service import DuplicateFile, ingest
    from .synth import generate, vendor_master

    db.init_db()
    with db.session() as s:
        for v in vendor_master():
            if not s.query(db.Vendor).filter_by(name=v["name"]).first():
                s.add(db.Vendor(name=v["name"], iban=v["iban"]))
        for po, v, amt, cur in DEMO_POS:
            if not s.query(db.PurchaseOrder).filter_by(po_number=po).first():
                s.add(db.PurchaseOrder(po_number=po, vendor_name=v, amount_total=amt, currency=cur))
    out = get_settings().data_dir / "samples"
    man = generate(out, n, photos, seed=random.randint(1, 10**6), po_numbers={p[1]: p[0] for p in DEMO_POS},
                   today=dt.date.today(), payment_qr=True, damaged_frac=0.15)  # a few stained/creased scans
    for m in man:
        try:
            ingest(m["file"], (out / m["file"]).read_bytes(), source="seed")
        except DuplicateFile:
            pass
    print(f"seeded {len(DEMO_POS)} POs and {len(man)} sample documents from {out}")


def main():
    ap = argparse.ArgumentParser("docflow")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    sub.add_parser("worker", help="RQ worker (needs DOCFLOW_REDIS_URL)")
    p = sub.add_parser("seed", help="demo POs + synthetic sample invoices")
    p.add_argument("-n", type=int, default=12)
    p.add_argument("--photos", type=float, default=0.4)
    p = sub.add_parser("process", help="ingest files/folders synchronously and print routing")
    p.add_argument("paths", nargs="+", type=Path)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if a.cmd == "serve":
        import uvicorn

        uvicorn.run("docflow.api:app", host=a.host, port=a.port, reload=a.reload)
    elif a.cmd == "worker":
        from redis import Redis
        from rq import Queue, Worker

        db.init_db()
        conn = Redis.from_url(get_settings().redis_url)
        Worker([Queue("docflow", connection=conn)], connection=conn).work()
    elif a.cmd == "seed":
        seed(a.n, a.photos)
    elif a.cmd == "process":
        from .service import _run, ingest

        db.init_db()
        files = [f for pth in a.paths for f in (sorted(pth.iterdir()) if pth.is_dir() else [pth]) if f.is_file()]
        for f in files:
            try:
                i = ingest(f.name, f.read_bytes(), "cli", enqueue_now=False, allow_duplicate=True)
            except ValueError:
                continue
            st = _run(i)
            with db.session() as s:
                d = s.get(db.Document, i)
                print(f"#{i} {f.name}: {d.doc_type} -> {st} | {d.routing_reason}")
