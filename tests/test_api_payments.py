import datetime as dt

import sqlalchemy as sa
from fastapi.testclient import TestClient

from docflow import db
from docflow.api import app
from docflow.config import get_settings


def _approved_invoice(s, total, due, currency="EUR", vendor="Payplan Test GmbH"):
    d = db.Document(filename="x.pdf", sha256="0" * 64, mime="application/pdf", stored_path="", status="approved",
                    doc_type="invoice", final={"vendor_name": vendor, "invoice_number": f"PP-{total}", "currency": currency,
                                               "total": total, "due_date": due})
    s.add(d)
    s.flush()
    return d.id


def test_payment_plan_mark_paid_and_audit_log():
    today = dt.date.today()
    with db.session() as s:
        a = _approved_invoice(s, 700.0, (today + dt.timedelta(days=1)).isoformat(), currency="SEK")
        b = _approved_invoice(s, 500.0, (today + dt.timedelta(days=2)).isoformat(), currency="SEK")
        c = _approved_invoice(s, 50.0, None, currency="SEK")
    with TestClient(app) as cl:
        p = cl.post("/api/payplan", json={"horizon_days": 7, "cash": {"SEK": {"opening": 1000}}}).json()
        sek = p["currencies"]["SEK"]
        rows = {r["id"]: r for r in sek["rows"]}
        assert rows[a]["status"] == "scheduled" and rows[b]["status"] == "unfunded"
        assert sek["extra_cash_needed"] == 200.0
        assert any(u["id"] == c and "due date" in u["reason"] for u in p["unplanned"])
        # cash arriving on b's due date funds it
        inflow = {"date": (today + dt.timedelta(days=2)).isoformat(), "amount": 200}
        p = cl.post("/api/payplan", json={"horizon_days": 7, "cash": {"SEK": {"opening": 1000, "inflows": [inflow]}}}).json()
        assert {r["id"]: r for r in p["currencies"]["SEK"]["rows"]}[b]["status"] == "scheduled"

        assert cl.post("/api/payments/mark-paid", json={"ids": [a], "reviewer": "ana"}).json()["paid"] == [a]
        p = cl.post("/api/payplan", json={"cash": {"SEK": {"opening": 1000}}}).json()
        assert a not in {r["id"] for r in p["currencies"]["SEK"]["rows"]}  # paid invoices leave the plan
        ev = cl.get(f"/api/events?document_id={a}").json()
        assert ev[0]["action"] == "paid" and ev[0]["actor"] == "ana"
        assert cl.get(f"/api/documents/{a}").json()["events"][-1]["action"] == "paid"
        cl.post(f"/api/payments/{a}/unpay")
        assert cl.get(f"/api/documents/{a}").json()["paid_at"] is None


def test_vendor_block_toggle():
    with TestClient(app) as cl:
        cl.post("/api/vendors", json={"name": "Blocky Ltd", "iban": "GB29 NWBK 6016 1331 9268 19"})
        v = next(v for v in cl.get("/api/vendors").json() if v["name"] == "Blocky Ltd")
        assert v["blocked"] is False and v["iban"] == "GB29NWBK60161331926819"
        cl.post(f"/api/vendors/{v['id']}/block", json={"blocked": True})
        assert next(x for x in cl.get("/api/vendors").json() if x["id"] == v["id"])["blocked"] is True
        assert cl.get("/api/events?action=vendor_blocked").json()[0]["detail"] == "Blocky Ltd"
        cl.delete(f"/api/vendors/{v['id']}")  # the test DB is shared: an extra vendor changes other tests' routing


def test_api_key_guard(monkeypatch):
    monkeypatch.setattr(get_settings(), "api_key", "s3cret")
    with TestClient(app) as cl:
        assert cl.get("/api/health").status_code == 200
        assert cl.get("/api/documents").status_code == 401
        assert cl.get("/api/documents", headers={"X-API-Key": "wrong"}).status_code == 401
        assert cl.get("/api/documents", headers={"X-API-Key": "s3cret"}).status_code == 200
        assert cl.get("/api/documents", headers={"Authorization": "Bearer s3cret"}).status_code == 200
        cl.cookies.set("docflow_key", "s3cret")
        assert cl.get("/api/documents").status_code == 200
        assert cl.get("/").status_code == 200  # the static UI stays reachable to ask for the key


def test_old_database_gets_new_columns(tmp_path):
    """Databases created by v0.1 lack the new columns; init_db adds them in place."""
    eng = sa.create_engine(f"sqlite:///{tmp_path}/old.db")
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE vendors (id INTEGER PRIMARY KEY, name VARCHAR(300), vat_id VARCHAR(64), "
                          "iban VARCHAR(64), erp_id VARCHAR(64))"))
        c.execute(sa.text("INSERT INTO vendors (name) VALUES ('Old Vendor')"))
        db.Base.metadata.create_all(c)  # creates the missing tables, but not missing columns
        db._add_missing_columns(c)
    cols = {c["name"] for c in sa.inspect(eng).get_columns("vendors")}
    assert "blocked" in cols
    with eng.connect() as c:
        assert c.execute(sa.text("SELECT blocked FROM vendors")).scalar() in (0, False)
