import datetime as dt

from docflow.synth import make_iban, make_invoice
from docflow.validation import errors, iban_ok, validate


class Lookup:
    def __init__(self, pos=None, dup=None):
        self.pos, self.dup = pos or {}, dup

    def get_po(self, n):
        return self.pos.get(n)

    def find_duplicate(self, v, n):
        return self.dup


TODAY = dt.date(2026, 11, 1)


def test_iban():
    assert iban_ok("DE89370400440532013000")[0]
    assert iban_ok("GB82 WEST 1234 5698 7654 32")[0]
    assert not iban_ok("DE89370400440532013001")[0]  # one digit off -> checksum fails
    assert not iban_ok("DE8937040044053201300")[0]  # wrong length
    assert iban_ok(make_iban("NL", "ABNA0417164300"))[0]


def test_clean_invoice_passes():
    for seed in range(30):
        gt, *_ = make_invoice(seed)
        gt["po_number"] = None
        res = validate("invoice", gt, Lookup(), today=TODAY)
        assert errors(res) == [], (seed, errors(res))


def test_misread_total_is_caught():
    gt, *_ = make_invoice(7)
    gt["po_number"] = None
    gt["total"] = round(gt["total"] + 50, 2)  # e.g. a '3' read as an '8'
    ids = {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}
    assert "totals" in ids


def test_misread_line_amount_is_caught():
    gt, *_ = make_invoice(11)
    gt["po_number"] = None
    gt["line_items"][0]["amount"] += 9
    ids = {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}
    assert "line_math:0" in ids and "lines_sum" in ids


def test_po_checks_and_duplicates():
    gt, *_ = make_invoice(3)
    gt["po_number"] = "PO-1"
    lk = Lookup({"PO-1": {"po_number": "PO-1", "vendor_name": gt["vendor_name"], "amount_total": gt["total"] - 100, "status": "open"}})
    ids = {e["id"] for e in errors(validate("invoice", gt, lk, today=TODAY))}
    assert ids == {"po_amount"}  # over-billing
    assert "po_exists" in {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}
    assert "duplicate" in {e["id"] for e in errors(validate("invoice", {**gt, "po_number": None}, Lookup(dup=42), today=TODAY))}


def test_dates():
    gt, *_ = make_invoice(5)
    gt.update(po_number=None, invoice_date="2026-13-02")
    assert "date:invoice_date" in {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}
    gt.update(invoice_date="2026-10-01", due_date="2026-09-01")
    assert "due_after_issue" in {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}


def test_net_total_mistaken_for_gross():
    gt, *_ = make_invoice(21)
    gt.update(po_number=None, subtotal=None, tax_amount=None)
    gt["line_items"] = [li | {"vat_rate": 19.0} for li in gt["line_items"]]
    gt["total"] = round(sum(li["amount"] for li in gt["line_items"]), 2)  # net sum returned as total
    assert "total_is_gross" in {e["id"] for e in errors(validate("invoice", gt, Lookup(), today=TODAY))}


class MasterLookup(Lookup):
    def __init__(self, master):
        super().__init__()
        self.master = master

    def vendors(self):
        return self.master


def test_vendor_master_and_iban_fraud():
    from docflow.synth import vendor_master

    gt, *_ = make_invoice(4)
    gt["po_number"] = None
    lk = MasterLookup(vendor_master())
    assert errors(validate("invoice", gt, lk, today=TODAY)) == []
    if gt["vendor_iban"]:
        forged = {**gt, "vendor_iban": make_iban("DE", "37040044" + "0000000001")}
        assert iban_ok(forged["vendor_iban"])[0]  # checksum is fine...
        assert "iban_master" in {e["id"] for e in errors(validate("invoice", forged, lk, today=TODAY))}  # ...but not on file
    assert "vendor_master" in {e["id"] for e in errors(validate("invoice", {**gt, "vendor_name": "Description"}, lk, today=TODAY))}


def test_future_due_date_is_normal_but_future_issue_date_is_not():
    import datetime as dt

    from docflow.validation import validate

    today = dt.date(2026, 6, 1)
    d = {"vendor_name": "X", "invoice_number": "1", "currency": "EUR", "total": 10.0,
         "invoice_date": "2026-05-30", "due_date": "2026-06-29"}
    res = {c["id"]: c["passed"] for c in validate("invoice", d, today=today)}
    assert res["date:due_date"] and res["date:invoice_date"] and res["due_after_issue"]
    res = {c["id"]: c["passed"] for c in validate("invoice", {**d, "invoice_date": "2026-06-20"}, today=today)}
    assert not res["date:invoice_date"]
    res = {c["id"]: c["passed"] for c in validate("invoice", {**d, "due_date": "2031-01-01"}, today=today)}
    assert not res["date:due_date"]


def test_iban_on_page_but_not_extracted_goes_to_review():
    base = {"vendor_name": "Nordwind Logistik AG", "invoice_number": "1", "invoice_date": "2025-01-01",
            "currency": "EUR", "total": 10.0}
    failed = lambda r: {c["id"] for c in r if not c["passed"]}  # noqa: E731
    # OCR misread the label ("TBAN") and the extractor returned no IBAN at all
    assert "iban_not_extracted" in failed(validate("invoice", base, page_text="TBAN: DE44 3704 0044 7449 3821 12"))
    assert "iban_not_extracted" in failed(validate("invoice", base, qr={"iban": "DE89370400440532013000"}))
    assert "iban_not_extracted" not in failed(validate("invoice", base, page_text="Thank you for your order"))
    assert "iban_not_extracted" not in failed(validate("invoice", base))  # no page text known: nothing to compare


def test_payment_term_over_a_year_means_a_misread_date():
    base = {"vendor_name": "Müller Bürotechnik GmbH", "invoice_number": "2025/7", "currency": "EUR", "total": 10.0}
    # real eval failure: invoice year 2025 read as 2020, due date read correctly
    bad = validate("invoice", {**base, "invoice_date": "2020-09-28", "due_date": "2025-11-12"}, today=dt.date(2026, 1, 1))
    assert "payment_term" in {c["id"] for c in bad if not c["passed"]}
    ok = validate("invoice", {**base, "invoice_date": "2025-09-28", "due_date": "2025-11-12"}, today=dt.date(2026, 1, 1))
    assert "payment_term" in {c["id"] for c in ok if c["passed"]}
