import copy
import io

import pypdfium2 as pdfium
import pytest

from docflow import db
from docflow.config import get_settings
from docflow.providers import MockProvider
from docflow.service import _run, ingest
from docflow.synth import make_invoice, render_pdf


def _doc(seed, po=None):
    from docflow.synth import VENDORS

    gt, loc, lab, rnd = make_invoice(seed, {v[0]: po[0] for v in VENDORS} if po else None)
    return gt, render_pdf(gt, loc, lab, rnd)


@pytest.fixture
def po():
    with db.session() as s:
        if not s.query(db.PurchaseOrder).filter_by(po_number="PO-T1").first():
            s.add(db.PurchaseOrder(po_number="PO-T1", vendor_name="x", amount_total=10**6))
    return "PO-T1"


def test_cascade_escalates_only_when_validation_fails(po):
    gt, pdf = next(d for d in (_doc(k, [po]) for k in range(101, 200)) if d[0]["po_number"] == po)
    with db.session() as s:  # PO belongs to this vendor (otherwise the vendor-mismatch warning routes to review)
        s.query(db.PurchaseOrder).filter_by(po_number=po).one().vendor_name = gt["vendor_name"]
    bad = copy.deepcopy(gt)
    bad["total"] = round(gt["total"] + 40, 2)  # small model misreads the total
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": bad, "mock-large": gt}))
    i = ingest("a.pdf", pdf, enqueue_now=False, allow_duplicate=True)
    assert _run(i) == "auto_approved"
    with db.session() as s:
        d = s.get(db.Document, i)
        assert d.tiers_tried == 2 and d.model_used == "mock-large"
        assert d.final["total"] == gt["total"]
        assert d.field_boxes["total"]["page"] == 0  # located on the page for the reviewer


def test_cheap_tier_suffices_for_clean_doc():
    gt, pdf = _doc(102)
    gt["po_number"] = None
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": gt, "mock-large": gt}))
    i = ingest("b.pdf", pdf, enqueue_now=False, allow_duplicate=True)
    assert _run(i) == "auto_approved"
    with db.session() as s:
        assert s.get(db.Document, i).tiers_tried == 1


def test_hallucinated_value_goes_to_review():
    gt, pdf = _doc(103)
    gt["po_number"] = None
    fake = copy.deepcopy(gt)
    fake["vendor_iban"] = "DE89370400440532013000"  # valid checksum but not on the page
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": fake, "mock-large": fake}))
    i = ingest("c.pdf", pdf, enqueue_now=False, allow_duplicate=True)
    assert _run(i) == "needs_review"
    with db.session() as s:
        d = s.get(db.Document, i)
        assert d.field_confidence["vendor_iban"] < 0.9 and "vendor_iban" in d.routing_reason


def test_budget_guard_blocks_paid_escalation(monkeypatch):
    monkeypatch.setattr(get_settings(), "monthly_budget_usd", 0.0)
    gt, pdf = _doc(104)
    bad = {**gt, "po_number": None, "total": gt["total"] + 1}
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": bad, "mock-large": gt}))
    i = ingest("d.pdf", pdf, enqueue_now=False, allow_duplicate=True)
    assert _run(i) == "needs_review"
    with db.session() as s:
        assert s.get(db.Document, i).tiers_tried == 1


def test_phone_photo_ingest_is_downscaled():
    import random

    from docflow.synth import phone_photo

    _, pdf = _doc(105)
    img = phone_photo(pdfium.PdfDocument(pdf)[0].render(scale=4).to_pil(), random.Random(1))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": {}}))
    i = ingest("p.jpg", buf.getvalue(), enqueue_now=False, allow_duplicate=True)
    with db.session() as s:
        assert max(s.get(db.Document, i).page_sizes[0]) <= get_settings().max_image_side
