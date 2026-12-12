"""Damaged documents (stains, folds, fading, specks, tilt, truncated files) must still be
extracted, or at worst routed to review: never rejected or failed outright."""
import io
import random

import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw

from docflow import baseline, db, enhance, ocr, payqr
from docflow.intake import to_pages
from docflow.providers import MockProvider
from docflow.service import _run, ingest
from docflow.synth import damage, make_invoice, render_pdf


def _page(seed=0, payment_qr=False, scale=2.2):
    gt, loc, lab, rnd = next(x for x in (make_invoice(s) for s in range(seed, seed + 100)) if x[0]["currency"] == "EUR")
    pdf = pdfium.PdfDocument(render_pdf(gt, loc, lab, rnd, payment_qr=payment_qr))
    img = pdf[0].render(scale=scale).to_pil()
    pdf.close()
    return gt, img


def _jpeg(img, quality=85):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


# ---------------------------------------------------------------- baseline regex fixes
def test_baseline_tax_label_needs_a_whole_word():
    text = "Acme Industrial Parts Inc.\nInvoice No. 77\nSubtotal 100.00\nVAT 20.00\nTotal Due 120.00"
    assert baseline.extract_invoice(text)["tax_amount"] == 20.0
    # "Industrial" contains "ust": that line must not be read as a tax line
    assert baseline.extract_invoice("Acme Industrial Parts 3 450.00\nTotal 450.00")["tax_amount"] is None
    de = "Müller GmbH\nZwischensumme (netto) 560,62 €\nUmsatzsteuer 54,02 €\nGesamtbetrag 614,64 €"
    assert baseline.extract_invoice(de)["tax_amount"] == 54.02


def test_baseline_does_not_take_a_vat_id_for_an_iban():
    text = "Brouwer BV\nVAT NL123456789B01\nInvoice No. 5\nTotal 10.00\nIBAN: NL91 ABNA 0417 1643 00"
    out = baseline.extract_invoice(text)
    assert out["vendor_vat_id"] == "NL123456789B01"
    assert out["vendor_iban"] == "NL91ABNA0417164300"
    # no IBAN printed at all: the VAT ID must not be returned in its place
    assert baseline.extract_invoice("Brouwer BV\nVAT NL123456789B01\nTotal 10.00")["vendor_iban"] is None


def test_baseline_reads_due_date_when_ocr_drops_the_umlaut():
    assert baseline.extract_invoice("X\nFallig am: 12.11.2025")["due_date"] == "2025-11-12"
    assert baseline.extract_invoice("X\nFällig am: 12.11.2025")["due_date"] == "2025-11-12"


def test_baseline_keeps_a_misread_iban_so_it_fails_the_checksum():
    # real Tesseract misreads from the eval: a dropped IBAN would let the invoice through
    assert baseline.extract_invoice("X\nIBAN: NL5S1 ABNA 5907 6035 43")["vendor_iban"] == "NL5S1ABNA5907603543"
    assert baseline.extract_invoice("X\nTBAN: DE44 3704 0044 7449 3821 12")["vendor_iban"] == "DE44370400447449382112"


# ---------------------------------------------------------------- image cleanup
def test_skew_is_detected_and_corrected():
    _, img = _page(scale=1.4)
    tilted = img.rotate(-4.0, resample=Image.BICUBIC, expand=True, fillcolor="white")
    angle, gain = enhance.estimate_skew(tilted)
    assert abs(angle - 4.0) <= 0.5 and gain > 1.15
    _, applied = enhance.deskew(img)
    assert applied == 0.0  # a straight page is left alone


def test_clean_removes_stain_but_keeps_text():
    page = Image.new("L", (1200, 1600), 245)
    d = ImageDraw.Draw(page)
    for y in range(200, 1400, 40):
        d.text((100, y), "Invoice 4711 total 1.234,56 EUR " * 3, fill=20)
    a = np.asarray(page, dtype=np.float32)
    yy, xx = np.mgrid[0:1600, 0:1200]
    stain = np.clip(1 - np.hypot(xx - 600, yy - 800) / 300, 0, 1) ** 0.5 * 0.35
    stained = Image.fromarray((a * (1 - stain)).astype(np.uint8))
    out = np.asarray(enhance.clean(stained), dtype=np.float32)
    inside, outside = (np.hypot(xx - 600, yy - 800) < 150), (np.hypot(xx - 600, yy - 800) > 450)
    paper = out > 128
    # paper under the stain is as white as paper elsewhere; text is still dark
    assert abs(out[inside & paper].mean() - out[outside & paper].mean()) < 8
    assert np.asarray(stained)[inside & paper].mean() < 200  # (it was clearly stained)
    assert out[np.asarray(page) < 100].mean() < 90


def test_assess_names_the_damage():
    _, img = _page(scale=1.4)
    assert enhance.assess(img)["issues"] == []
    faded = damage(img, random.Random(1), kinds=["fade"], strength=1.6)
    assert "faded / low contrast" in enhance.assess(faded)["issues"]


@pytest.mark.skipif(not payqr.available(), reason="zxing-cpp not installed")
def test_payment_qr_survives_damage():
    gt, img = _page(payment_qr=True)
    for k in range(5):
        d = damage(img, random.Random(k), kinds=["stain", "fade", "specks", "crease"], strength=1.3)
        d.thumbnail((1600, 1600))
        qr = payqr.decode_payment_qr([d])
        assert qr and qr["iban"] == gt["vendor_iban"] and qr["amount"] == gt["total"]


def test_ocr_retries_on_cleaned_page(monkeypatch):
    """Simulated Tesseract that only reads the cleaned (grayscale) version well."""
    good = [{"t": f"word{i}", "c": 0.95, "b": [0, 0, 0.1, 0.1], "l": "1.1.1"} for i in range(30)]
    bad = [{"t": "~", "c": 0.3, "b": [0, 0, 0.1, 0.1], "l": "1.1.1"}, {"t": "Inv0", "c": 0.4, "b": [0, 0, 0.1, 0.1], "l": "1"}]
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_words", lambda img, lang="eng+deu": good if img.mode == "L" else bad)
    _, img = _page(scale=1.0)
    words, version = ocr.ocr_words_robust(img)
    assert version == "cleaned" and words == good
    words, version = ocr.ocr_words_robust(img, enhance=False)
    assert version == "original" and words == bad


# ---------------------------------------------------------------- damaged files
def test_truncated_photo_is_salvaged():
    _, img = _page(scale=1.4)
    data = _jpeg(img)
    pages = to_pages(data[: int(len(data) * 0.7)], "image/jpeg")  # upload cut off at 70%
    assert len(pages) == 1 and min(pages[0].size) > 500


def test_unreadable_pdf_is_refused_clearly():
    with pytest.raises(ValueError, match="damaged"):
        to_pages(b"%PDF-1.7\n" + b"\x00garbage" * 50, "application/pdf")


def test_tilted_scan_is_straightened_but_born_digital_pdf_is_not():
    gt, loc, lab, rnd = make_invoice(5)
    pdf = render_pdf(gt, loc, lab, rnd)
    native = to_pages(pdf, "application/pdf")[0]
    doc = pdfium.PdfDocument(pdf)
    w, h = doc[0].get_size()
    doc.close()
    assert abs(native.size[0] / native.size[1] - w / h) < 0.01  # page geometry untouched
    _, img = _page(scale=1.4)
    tilted = img.rotate(3.5, resample=Image.BICUBIC, expand=True, fillcolor="white")
    straight = to_pages(_jpeg(tilted), "image/jpeg")[0]
    assert abs(enhance.estimate_skew(straight)[0]) < 0.5


# ---------------------------------------------------------------- end to end
def test_damaged_invoice_is_processed_not_failed():
    gt, img = _page(seed=40)
    gt["po_number"] = None
    bad = damage(img, random.Random(3), kinds=["stain", "crease", "fade", "specks", "torn_corner", "tilt"])
    MockProvider.script = staticmethod(lambda pages, txt: ("invoice", {"mock-small": gt, "mock-large": gt}))
    i = ingest("damaged.jpg", _jpeg(bad), enqueue_now=False, allow_duplicate=True)
    assert _run(i) in ("auto_approved", "needs_review")
    with db.session() as s:
        d = s.get(db.Document, i)
        assert d.extracted["total"] == gt["total"]
        ev = s.query(db.Event).filter_by(document_id=i, action="processed").one()
        assert "page quality" in ev.detail


def test_failing_model_tier_falls_through_to_the_next():
    gt, img = _page(seed=60)
    gt["po_number"] = None

    def script(pages, txt):
        return "invoice", {"mock-small": {"total": "not a number"}, "mock-large": gt}  # small tier breaks

    MockProvider.script = staticmethod(script)
    i = ingest("flaky.jpg", _jpeg(img), enqueue_now=False, allow_duplicate=True)
    assert _run(i) != "failed"
    with db.session() as s:
        d = s.get(db.Document, i)
        assert d.model_used == "mock-large" and d.extracted["total"] == gt["total"]
