import copy

from fastapi.testclient import TestClient

from docflow import db
from docflow.api import app
from docflow.providers import MockProvider
from docflow.service import _run
from docflow.synth import make_invoice, render_pdf


def test_upload_review_corrections_metrics_export(monkeypatch):
    import docflow.service as svc

    monkeypatch.setattr(svc, "enqueue", lambda i: _run(i))
    monkeypatch.setattr("docflow.api.enqueue", lambda i: _run(i))
    gt, loc, lab, rnd = make_invoice(201)
    gt["po_number"] = None
    bad = copy.deepcopy(gt)
    bad["invoice_number"] = "XX-0000"  # wrong & not on page -> low confidence -> review
    MockProvider.script = staticmethod(lambda p, t: ("invoice", {"mock-small": bad, "mock-large": bad}))
    pdf = render_pdf(gt, loc, lab, rnd)
    with TestClient(app) as c:
        r = c.post("/api/documents", files=[("files", ("inv.pdf", pdf, "application/pdf"))])
        doc_id = r.json()[0]["id"]
        d = c.get(f"/api/documents/{doc_id}").json()
        assert d["status"] == "needs_review"
        assert c.get(f"/api/documents/{doc_id}/pages/0").status_code == 200
        # live revalidation
        v = c.post(f"/api/documents/{doc_id}/validate", json={"doc_type": "invoice", "data": {**gt, "total": 1}}).json()
        assert any(not x["passed"] for x in v["validation"])
        # reviewer fixes the invoice number
        fixed = {**d["extracted"], "invoice_number": gt["invoice_number"]}
        assert c.post(f"/api/documents/{doc_id}/review", json={"action": "approve", "doc_type": "invoice", "data": fixed, "seconds": 7}).json()["status"] == "approved"
        with db.session() as s:
            cs = s.query(db.Correction).filter_by(document_id=doc_id).all()
            assert [(x.field_path, x.predicted, x.corrected) for x in cs] == [("invoice_number", "XX-0000", gt["invoice_number"])]
        with db.session() as s:  # an audited doc exercises the corrections relationship in metrics
            s.get(db.Document, doc_id).audit = True
        m = c.get("/api/metrics").json()
        assert m["audited"] == 1 and m["audit_clean_rate"] == 0.0  # invoice_number (critical) was corrected
        assert m["reviewed_docs"] >= 1 and any(f["field"] == "invoice_number" and f["corrected"] >= 1 for f in m["field_accuracy"])
        csv = c.get("/api/export.csv?doc_type=invoice").text
        assert gt["invoice_number"] in csv
        jl = c.get("/api/training/export.jsonl").text
        assert gt["invoice_number"] in jl
        # duplicate upload is detected
        r2 = c.post("/api/documents", files=[("files", ("inv.pdf", pdf, "application/pdf"))])
        assert r2.json()[0]["status"] == "duplicate"
        assert c.get("/").status_code == 200 and "Docflow" in c.get("/").text
