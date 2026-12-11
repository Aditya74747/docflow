"""Payment-side rules: payment QR codes, references, VAT-ID check digits, block list."""
import io

import pypdfium2 as pdfium
import pytest

from docflow import payqr
from docflow.synth import de_vat_check_digit, make_iban, make_invoice, render_pdf
from docflow.validation import ch_uid_ok, de_vat_ok, payment_reference_ok, qrr_ok, validate, vat_id_check

QR_IBAN = make_iban("CH", "30000" + "123456789012")  # IID 30000-31999 = QR-IBAN
PLAIN_CH_IBAN = make_iban("CH", "00762" + "011623852957")


def qrr(body26: str) -> str:
    """Append the recursive mod-10 check digit to 26 digits."""
    table = (0, 9, 4, 6, 8, 2, 7, 1, 3, 5)
    carry = 0
    for ch in body26:
        carry = table[(carry + int(ch)) % 10]
    return body26 + str((10 - carry) % 10)


def rf(ref: str) -> str:
    num = "".join(str(int(c, 36)) for c in ref + "RF00")
    return f"RF{98 - int(num) % 97:02d}{ref}"


class Vendors:
    def __init__(self, vendors):
        self._v = vendors

    def get_po(self, po_number):
        return None

    def find_duplicate(self, vendor_name, invoice_number):
        return None

    def vendors(self):
        return self._v


def ids(checks, passed=None):
    return {c["id"] for c in checks if passed is None or c["passed"] == passed}


# ---------------------------------------------------------------- QR payloads
def test_parse_swiss_qr_payload():
    text = payqr.swiss_payload("Alpenblick AG", QR_IBAN, 1250.4, "CHF", "QRR", qrr("2100000000003139471430009"[:26]))
    qr = payqr.parse_payment_qr(text)
    assert qr["format"] == "swiss_qr" and qr["iban"] == QR_IBAN and qr["amount"] == 1250.4
    assert qr["currency"] == "CHF" and qr["reference_type"] == "QRR" and qr["creditor_name"] == "Alpenblick AG"


def test_parse_epc_payload():
    qr = payqr.parse_payment_qr(payqr.epc_payload("Nordwind Logistik AG", "DE44370400447448382112", 99.5, "EUR", "RF18539007547034"))
    assert qr == {"format": "epc", "iban": "DE44370400447448382112", "creditor_name": "Nordwind Logistik AG",
                  "creditor_country": None, "amount": 99.5, "currency": "EUR", "reference_type": "SCOR",
                  "reference": "RF18539007547034", "message": None}
    assert payqr.parse_payment_qr("https://example.com") is None


@pytest.mark.skipif(not payqr.available(), reason="zxing-cpp not installed")
def test_qr_decoded_from_rendered_invoice():
    gt, loc, lab, rnd = next(x for x in (make_invoice(s) for s in range(300, 400)) if x[0]["currency"] == "EUR")
    pdf = render_pdf(gt, loc, lab, rnd, payment_qr=True)
    page = pdfium.PdfDocument(pdf)[0].render(scale=1600 / 842).to_pil()
    qr = payqr.decode_payment_qr([page])
    assert qr and qr["iban"] == gt["vendor_iban"] and qr["amount"] == gt["total"] and qr["currency"] == "EUR"


# ---------------------------------------------------------------- QR cross-check
def test_qr_cross_check_catches_misread_total_and_iban():
    gt, *_ = make_invoice(312)
    assert gt["vendor_iban"]
    qr = {"format": "epc", "iban": gt["vendor_iban"], "amount": gt["total"], "currency": gt["currency"], "reference": None}
    ok = validate("invoice", gt, qr=qr)
    assert {"qr:iban", "qr:total", "qr:currency"} <= ids(ok, passed=True)
    bad = {**gt, "total": gt["total"] + 10, "vendor_iban": "DE89370400440532013000"}
    failed = ids(validate("invoice", bad, qr=qr), passed=False)
    assert {"qr:iban", "qr:total"} <= failed


# ---------------------------------------------------------------- references
def test_payment_reference_checksums():
    good_qrr = qrr("21000000000031394714300090"[:26])
    assert qrr_ok(good_qrr)
    assert payment_reference_ok(good_qrr)[0] is True
    bad_qrr = good_qrr[:-1] + str((int(good_qrr[-1]) + 1) % 10)
    assert payment_reference_ok(bad_qrr)[0] is False
    assert payment_reference_ok(rf("539007547034"))[0] is True
    assert payment_reference_ok("RF19539007547034")[0] is False
    assert payment_reference_ok("Rechnung 4711")[0] is None  # free text: nothing to verify


def test_qr_iban_requires_qr_reference():
    base = {"vendor_name": "Alpenblick AG", "invoice_number": "1", "invoice_date": "2025-01-01", "currency": "CHF", "total": 10.0}
    no_ref = validate("invoice", {**base, "vendor_iban": QR_IBAN})
    assert "qr_iban" in ids(no_ref, passed=False)
    with_ref = validate("invoice", {**base, "vendor_iban": QR_IBAN, "payment_reference": qrr("1" * 26)})
    assert "qr_iban" in ids(with_ref, passed=True)
    wrong_iban = validate("invoice", {**base, "vendor_iban": PLAIN_CH_IBAN, "payment_reference": qrr("1" * 26)})
    assert "qr_iban" in ids(wrong_iban, passed=False)


# ---------------------------------------------------------------- VAT IDs
def test_vat_id_check_digits():
    assert de_vat_ok("13646988" + de_vat_check_digit("13646988"))
    assert not de_vat_ok("136469881" if de_vat_check_digit("13646988") != "1" else "136469882")
    assert ch_uid_ok("116281710")  # CHE-116.281.710 (published example)
    assert not ch_uid_ok("116281711")
    assert vat_id_check("CHE-116.281.710 MWST")[0]
    assert not vat_id_check("CHE-116.281.711")[0]


def test_synthetic_german_vat_ids_are_valid():
    for seed in range(400, 460):
        gt, *_ = make_invoice(seed)
        if (gt["vendor_vat_id"] or "").startswith("DE"):
            assert vat_id_check(gt["vendor_vat_id"])[0], gt["vendor_vat_id"]


# ---------------------------------------------------------------- block list & plausibility
def test_blocked_vendor_and_blocked_iban():
    gt, *_ = make_invoice(311)
    assert gt["vendor_iban"]
    blocked = Vendors([{"name": gt["vendor_name"], "iban": gt["vendor_iban"], "blocked": True}])
    failed = ids(validate("invoice", gt, blocked), passed=False)
    assert "vendor_blocked" in failed
    # a different vendor name printed next to the blocked IBAN is still blocked
    other = Vendors([{"name": "Shell Company Ltd", "iban": gt["vendor_iban"], "blocked": True}])
    assert "iban_blocked" in ids(validate("invoice", gt, other), passed=False)
    clean = Vendors([{"name": gt["vendor_name"], "iban": gt["vendor_iban"], "blocked": False}])
    assert not {"vendor_blocked", "iban_blocked"} & ids(validate("invoice", gt, clean), passed=False)


def test_non_positive_total_is_an_error():
    gt, *_ = make_invoice(312)
    assert "total_positive" in ids(validate("invoice", {**gt, "total": -5.0}), passed=False)


def test_pdf_text_layer_gives_word_boxes():
    from docflow.ocr import locate, pdf_text_words

    gt, loc, lab, rnd = make_invoice(313)
    words = pdf_text_words(render_pdf(gt, loc, lab, rnd), 4)
    assert len(words) == 1 and len(words[0]) > 20
    score, box = locate(gt["total"], words[0], "amount")
    assert score >= 0.95 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
    score, _ = locate(gt["invoice_number"], words[0], "id")
    assert score == 1.0


def test_photo_without_ocr_never_goes_straight_through(monkeypatch):
    """No text layer and no Tesseract = no grounding: route to review instead of trusting the model."""
    from docflow import pipeline
    from docflow.db import Document, session
    from docflow.providers import MockProvider
    from docflow.service import _run, ingest

    monkeypatch.setattr(pipeline, "ocr_available", lambda: False)
    gt, loc, lab, rnd = make_invoice(314)
    gt["po_number"] = None
    img = pdfium.PdfDocument(render_pdf(gt, loc, lab, rnd))[0].render(scale=2).to_pil()
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    MockProvider.script = staticmethod(lambda p, t: ("invoice", {"mock-small": gt, "mock-large": gt}))
    i = ingest("photo.jpg", buf.getvalue(), enqueue_now=False, allow_duplicate=True)
    assert _run(i) == "needs_review"
    with session() as s:
        assert "no text layer or OCR" in s.get(Document, i).routing_reason
