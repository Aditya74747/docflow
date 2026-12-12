"""Deterministic business-rule validation.

A VLM can read a '7' as a '1'. It cannot make that misread also satisfy
qty x price = amount, sum(lines) = subtotal, subtotal + VAT = total and mod-97 at the same
time. These checks are what turn "usually right" into "safe to post to the ERP".

Each check returns {id, fields, severity, passed, message}. severity=error blocks
straight-through processing; warning is shown to the reviewer but does not block.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from rapidfuzz import fuzz

from .schemas import CRITICAL

ISO_CURRENCIES = set(
    "EUR USD GBP CHF JPY CNY SEK NOK DKK PLN CZK HUF RON BGN HRK TRY INR SGD MYR IDR THB PHP VND HKD "
    "AUD NZD CAD MXN BRL ZAR AED SAR ILS KRW TWD RUB UAH".split()
)
IBAN_LEN = {
    "AD": 24, "AE": 23, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18,
    "EE": 20, "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26,
    "IT": 27, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15, "PL": 28,
    "PT": 25, "RO": 24, "SA": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "TR": 26,
}
VAT_RE = {
    "DE": r"DE\d{9}", "AT": r"ATU\d{8}", "FR": r"FR[0-9A-Z]{2}\d{9}", "NL": r"NL\d{9}B\d{2}",
    "BE": r"BE[01]\d{9}", "IT": r"IT\d{11}", "ES": r"ES[0-9A-Z]\d{7}[0-9A-Z]", "GB": r"GB(\d{9}|\d{12})",
    "PL": r"PL\d{10}", "CH": r"CHE\d{9}(MWST|TVA|IVA)?",
}
COMMON_VAT_RATES = {0, 2.5, 3, 4, 5, 6, 7, 8, 8.1, 9, 10, 12, 13, 14, 15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 27}


class POLookup(Protocol):
    def get_po(self, po_number: str) -> dict | None: ...
    def find_duplicate(self, vendor_name: str, invoice_number: str) -> int | None: ...
    def vendors(self) -> list[dict] | None: ...  # None = no vendor master available


class NullLookup:
    def get_po(self, po_number):
        return None

    def find_duplicate(self, vendor_name, invoice_number):
        return None

    def vendors(self):
        return None


@dataclass
class Ctx:
    tol: float
    lookup: POLookup
    today: dt.date
    qr: dict | None = None  # decoded payment QR (payqr.py), an independent reading of IBAN/amount
    page_text: str | None = None  # PDF text layer / OCR of the page, when known
    hidden_text: str | None = None  # PDF text-layer words that are not visible on the page


def check(id_, fields, ok, msg, severity="error"):
    return {"id": id_, "fields": fields, "severity": severity, "passed": bool(ok), "message": msg}


def close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol + 1e-9


def _date(s) -> dt.date | None:
    if not s:
        return None
    try:
        return dt.date.fromisoformat(str(s))
    except ValueError:
        return None


def iban_ok(iban: str) -> tuple[bool, str]:
    s = re.sub(r"\s+", "", iban or "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{8,30}", s):
        return False, "IBAN format invalid"
    if s[:2] in IBAN_LEN and len(s) != IBAN_LEN[s[:2]]:
        return False, f"IBAN length {len(s)} != {IBAN_LEN[s[:2]]} for {s[:2]}"
    num = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    if int(num) % 97 != 1:
        return False, "IBAN checksum (mod-97) failed"
    return True, "IBAN checksum valid"


_MOD10_TABLE = (0, 9, 4, 6, 8, 2, 7, 1, 3, 5)


def mod97_ok(s: str) -> bool:
    """ISO 7064 MOD 97-10 on a rearranged alphanumeric string (IBAN, RF creditor reference)."""
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def qrr_ok(ref: str) -> bool:
    """Swiss QR reference: 27 digits, last one is a recursive mod-10 check digit."""
    carry = 0
    for ch in ref[:-1]:
        carry = _MOD10_TABLE[(carry + int(ch)) % 10]
    return (10 - carry) % 10 == int(ref[-1])


def is_qr_iban(iban: str) -> bool:
    """CH/LI IBAN whose institution id is 30000-31999: only payable with a QR reference."""
    s = _norm_id(iban)
    return len(s) == 21 and s[:2] in ("CH", "LI") and s[4:9].isdigit() and 30000 <= int(s[4:9]) <= 31999


def payment_reference_ok(ref: str) -> tuple[bool | None, str]:
    """(None, ...) when the reference has no checksum to verify (free text)."""
    s = _norm_id(ref)
    if s.startswith("RF"):
        if not re.fullmatch(r"RF\d{2}[0-9A-Z]{1,21}", s):
            return False, f"RF reference {s} malformed"
        return (True, "RF creditor reference checksum valid") if mod97_ok(s) else (False, "RF creditor reference checksum (ISO 11649) failed")
    if re.fullmatch(r"\d{27}", s):
        return (True, "QR reference check digit valid") if qrr_ok(s) else (False, "QR reference check digit (mod-10) failed")
    return None, "free-text reference"


def de_vat_ok(digits: str) -> bool:
    """German USt-IdNr: 9 digits, the last is an ISO 7064 MOD 11,10 check digit."""
    p = 10
    for ch in digits[:8]:
        s = (int(ch) + p) % 10 or 10
        p = (2 * s) % 11
    return (11 - p) % 10 == int(digits[8])


def ch_uid_ok(digits: str) -> bool:
    """Swiss UID (CHE-123.456.789): 9 digits, last is a mod-11 check digit (weights 5,4,3,2,7,6,5,4)."""
    s = sum(int(d) * w for d, w in zip(digits[:8], (5, 4, 3, 2, 7, 6, 5, 4)))
    c = 11 - s % 11
    if c == 10:
        return False
    return (0 if c == 11 else c) == int(digits[8])


def vat_id_check(raw: str) -> tuple[bool, str]:
    v = re.sub(r"[\s.-]", "", raw).upper()
    pat = VAT_RE.get(v[:2])
    ok = bool(re.fullmatch(pat, v)) if pat else bool(re.fullmatch(r"[A-Z]{2}[0-9A-Z]{2,13}", v))
    if not ok:
        return False, f"VAT ID {v} malformed"
    if v.startswith("DE") and not de_vat_ok(v[2:11]):
        return False, f"VAT ID {v} check digit invalid"
    if v.startswith("CHE") and not ch_uid_ok(v[3:12]):
        return False, f"UID {v} check digit (mod-11) invalid"
    return True, f"VAT ID {v} well-formed"


def _payment(d):
    """Payment reference checksums and the Swiss QR-IBAN <-> QR-reference rule."""
    out = []
    ref, iban = d.get("payment_reference"), d.get("vendor_iban")
    if ref:
        ok, msg = payment_reference_ok(ref)
        if ok is not None:
            out.append(check("payment_reference", ["payment_reference"], ok, msg))
    if iban and is_qr_iban(iban):
        qrr = bool(ref) and bool(re.fullmatch(r"\d{27}", _norm_id(ref)))
        out.append(check("qr_iban", ["vendor_iban", "payment_reference"], qrr,
                         "QR-IBAN with QR reference" if qrr else "QR-IBAN requires a 27-digit QR reference"))
    elif iban and ref and re.fullmatch(r"\d{27}", _norm_id(ref)):
        out.append(check("qr_iban", ["vendor_iban", "payment_reference"], False,
                         "QR reference used with an IBAN that is not a QR-IBAN"))
    return out


# "IBAN" as OCR tends to misread it (TBAN, 1BAN, lBAN) followed by something IBAN-like
IBAN_ON_PAGE = re.compile(r"\b[I1lT|]BAN\b\s*:?\s*[A-Z]{2}[0-9A-Z]{2}[\s0-9A-Z]{8,}", re.I)


def _iban_missed(ctx: Ctx):
    """The page shows an IBAN (or the payment QR carries one) but none was extracted. Bank
    details are what money is sent to, so a silently dropped IBAN must not go straight
    through: an extractor that cannot read it has to say so via review."""
    src = None
    if ctx.qr and ctx.qr.get("iban"):
        src = "the payment QR code carries one"
    elif ctx.page_text and IBAN_ON_PAGE.search(ctx.page_text):
        src = "the page shows one"
    if not src:
        return []
    return [check("iban_not_extracted", ["vendor_iban"], False, f"no IBAN extracted, but {src}")]


def _qr_cross(d, ctx: Ctx, amount_field="total"):
    """Compare the extraction with the decoded payment QR, field by field."""
    qr = ctx.qr
    if not qr:
        return []
    out = []
    if qr.get("iban") and d.get("vendor_iban"):
        ok = _norm_id(d["vendor_iban"]) == qr["iban"]
        out.append(check("qr:iban", ["vendor_iban"], ok,
                         "IBAN matches the payment QR code" if ok else f"IBAN differs from the payment QR code ({qr['iban']})"))
    if qr.get("amount") is not None and d.get(amount_field) is not None:
        ok = close(float(d[amount_field]), qr["amount"], ctx.tol)
        out.append(check("qr:total", [amount_field], ok,
                         f"{amount_field} matches the payment QR amount {qr['amount']:.2f}" if ok
                         else f"{amount_field} {d[amount_field]:.2f} differs from the payment QR amount {qr['amount']:.2f}"))
    if qr.get("currency") and d.get("currency"):
        ok = d["currency"].upper() == qr["currency"].upper()
        out.append(check("qr:currency", ["currency"], ok,
                         "currency matches the payment QR code" if ok else f"currency differs from the payment QR code ({qr['currency']})"))
    if qr.get("reference") and d.get("payment_reference"):
        ok = _norm_id(d["payment_reference"]) == _norm_id(qr["reference"])
        out.append(check("qr:reference", ["payment_reference"], ok,
                         "payment reference matches the QR code" if ok else "payment reference differs from the QR code"))
    return out


def _required(doc_type, d):
    out = []
    for f in CRITICAL.get(doc_type, []):
        v = d.get(f)
        out.append(check(f"required:{f}", [f], v not in (None, "", []), f"{f} present" if v not in (None, "", []) else f"{f} missing"))
    return out


# Dates that normally lie ahead: an invoice received today is due in 14-60 days.
FUTURE_OK = {"due_date"}


def _dates(d, fields, ctx: Ctx):
    out = []
    for f in fields:
        v = d.get(f)
        if v in (None, ""):
            continue
        dd = _date(v)
        if dd is None:
            out.append(check(f"date:{f}", [f], False, f"{f} '{v}' is not a valid YYYY-MM-DD date"))
        elif f in FUTURE_OK and dd > ctx.today + dt.timedelta(days=3 * 366):
            out.append(check(f"date:{f}", [f], False, f"{f} {v} is implausibly far in the future"))
        elif f not in FUTURE_OK and dd > ctx.today + dt.timedelta(days=1):
            out.append(check(f"date:{f}", [f], False, f"{f} {v} is in the future"))
        elif dd.year < 2000:
            out.append(check(f"date:{f}", [f], False, f"{f} {v} is implausibly old"))
        else:
            out.append(check(f"date:{f}", [f], True, f"{f} valid"))
    return out


def _lines_math(d, ctx, with_qty=True):
    out = []
    lines = d.get("line_items") or []
    for i, li in enumerate(lines):
        q, p, a = li.get("quantity"), li.get("unit_price"), li.get("amount")
        if with_qty and q is not None and p is not None and a is not None:
            exp = q * p
            # unit price may be net while amount is gross: accept either
            gross = exp * (1 + (li.get("vat_rate") or 0) / 100)
            ok = close(exp, a, ctx.tol) or close(gross, a, ctx.tol)
            out.append(
                check(
                    f"line_math:{i}",
                    [f"line_items[{i}].quantity", f"line_items[{i}].unit_price", f"line_items[{i}].amount"],
                    ok,
                    f"line {i + 1}: {q:g} x {p:.2f} = {exp:.2f}" + ("" if ok else f" but amount is {a:.2f}"),
                )
            )
    return out


def _norm_id(s):
    return re.sub(r"[^0-9A-Z]", "", str(s or "").upper())


def _vendor_master(d, ctx):
    """Who is this from, and is the bank account the one we have on file?"""
    master = ctx.lookup.vendors() if hasattr(ctx.lookup, "vendors") else None
    if not master:
        return []
    out = []
    iban = _norm_id(d.get("vendor_iban"))
    blocked_ibans = {_norm_id(v.get("iban")) for v in master if v.get("blocked") and v.get("iban")}
    if iban and iban in blocked_ibans:
        out.append(check("iban_blocked", ["vendor_iban"], False, "IBAN belongs to a blocked vendor: do not pay"))
    if not d.get("vendor_name"):
        return out
    master = [v for v in master if v.get("name")]
    vat = _norm_id(d.get("vendor_vat_id"))
    best, score = None, 0.0
    for v in master:
        if vat and _norm_id(v.get("vat_id")) == vat:
            best, score = v, 100.0
            break
        sc = fuzz.token_sort_ratio(d["vendor_name"].lower(), v["name"].lower())
        if sc > score:
            best, score = v, sc
    if score >= 90:
        out.append(check("vendor_master", ["vendor_name"], True, f"vendor matches master record '{best['name']}'"))
        if best.get("blocked"):
            out.append(check("vendor_blocked", ["vendor_name"], False, f"vendor '{best['name']}' is blocked: do not pay"))
    elif score >= 70:
        out.append(check("vendor_master", ["vendor_name"], False,
                         f"vendor '{d['vendor_name']}' only {score:.0f}% similar to master record '{best['name']}'"))
    else:
        out.append(check("vendor_master", ["vendor_name"], False, "vendor not in vendor master (new vendor or misread name)"))
        return out
    miban = _norm_id(best.get("iban"))
    if iban and miban:
        out.append(check("iban_master", ["vendor_iban"], iban == miban,
                         "IBAN matches vendor master" if iban == miban
                         else "IBAN differs from vendor master: possible bank-detail fraud, verify by phone"))
    return out


def _sum_checks(d, ctx, lines_field_paths=True):
    out = []
    lines = d.get("line_items") or []
    amts = [li.get("amount") for li in lines]
    sub, tax, tot = d.get("subtotal"), d.get("tax_amount"), d.get("total")
    if lines and all(a is not None for a in amts):
        s = round(sum(amts), 2)
        targets = [("subtotal", sub), ("total", tot)]
        matched = [name for name, v in targets if v is not None and close(s, v, ctx.tol)]
        vat_lines = any((li.get("vat_rate") or 0) > 0 for li in lines)
        if matched == ["total"] and vat_lines and sub is None:
            # net line amounts add up to "total" although the lines carry VAT: the model
            # (or regex) most likely returned the net subtotal as the total.
            out.append(check("total_is_gross", ["total"], False,
                             f"total {tot:.2f} equals the net line sum but lines carry VAT: is this the subtotal?"))
            matched = []
        if sub is not None or tot is not None:
            fields = [f"line_items[{i}].amount" for i in range(len(lines))] + [n for n, v in targets if v is not None]
            out.append(
                check(
                    "lines_sum",
                    fields,
                    bool(matched),
                    f"sum of {len(lines)} line amounts = {s:.2f}"
                    + (f" matches {matched[0]}" if matched else f"; subtotal={sub} total={tot}"),
                )
            )
    if sub is not None and tax is not None and tot is not None:
        ok = close(sub + tax, tot, ctx.tol)
        out.append(
            check("totals", ["subtotal", "tax_amount", "total"], ok,
                  f"subtotal {sub:.2f} + tax {tax:.2f} = {sub + tax:.2f}" + ("" if ok else f" != total {tot:.2f}"))
        )
    return out


def _vat(d, ctx):
    out = []
    lines = d.get("line_items") or []
    sub, tax = d.get("subtotal"), d.get("tax_amount")
    if tax is None:
        return out
    rated = [li for li in lines if li.get("vat_rate") is not None and li.get("amount") is not None]
    if rated and len(rated) == len(lines):
        exp = round(sum(li["amount"] * li["vat_rate"] / 100 for li in rated), 2)
        ok = close(exp, tax, ctx.tol + 0.01 * len(rated))
        out.append(check("vat_math", ["tax_amount"] + [f"line_items[{i}].vat_rate" for i in range(len(lines))], ok,
                         f"VAT from line rates = {exp:.2f}" + ("" if ok else f" but tax_amount is {tax:.2f}")))
    elif sub:
        rate = round(tax / sub * 100, 1)
        ok = any(abs(rate - r) <= 0.15 for r in COMMON_VAT_RATES)
        out.append(check("vat_rate", ["tax_amount", "subtotal"], ok,
                         f"implied VAT rate {rate}%" + ("" if ok else " is not a standard rate"), "warning"))
    return out


def validate_invoice(d: dict, ctx: Ctx) -> list[dict]:
    out = _required("invoice", d)
    out += _dates(d, ["invoice_date", "due_date"], ctx)
    a, b = _date(d.get("invoice_date")), _date(d.get("due_date"))
    if a and b:
        out.append(check("due_after_issue", ["due_date", "invoice_date"], b >= a, f"due {b} {'>=' if b >= a else '<'} issued {a}"))
        if b >= a:  # a payment term over a year means one of the two dates is misread (e.g. year 2025 read as 2020)
            term = (b - a).days
            out.append(check("payment_term", ["due_date", "invoice_date"], term <= 366,
                             f"payment term {term} days" + ("" if term <= 366 else ": one of the dates is probably misread")))
    out += _lines_math(d, ctx)
    out += _sum_checks(d, ctx)
    out += _vat(d, ctx)
    if d.get("total") is not None:
        ok = d["total"] > 0
        out.append(check("total_positive", ["total"], ok,
                         "total is positive" if ok else f"total {d['total']:.2f} is not positive (credit note?)"))
    if d.get("vendor_iban"):
        ok, msg = iban_ok(d["vendor_iban"])
        out.append(check("iban", ["vendor_iban"], ok, msg))
    else:
        out += _iban_missed(ctx)
    out += _payment(d)
    out += _qr_cross(d, ctx)
    if d.get("vendor_vat_id"):
        ok, msg = vat_id_check(d["vendor_vat_id"])
        out.append(check("vat_id_format", ["vendor_vat_id"], ok, msg, "warning"))
    if d.get("currency"):
        ok = d["currency"].upper() in ISO_CURRENCIES
        out.append(check("currency", ["currency"], ok, f"currency {d['currency']}" + ("" if ok else " is not ISO 4217")))
    if d.get("po_number"):
        out += _po_match(d, ctx)
    out += _vendor_master(d, ctx)
    if d.get("vendor_name") and d.get("invoice_number"):
        dup = ctx.lookup.find_duplicate(d["vendor_name"], d["invoice_number"])
        out.append(check("duplicate", ["invoice_number", "vendor_name"], dup is None,
                         "no duplicate" if dup is None else f"possible duplicate of document #{dup}"))
    return out


def _po_match(d, ctx, amount_field="total"):
    out = []
    po = ctx.lookup.get_po(str(d["po_number"]).strip())
    if po is None:
        out.append(check("po_exists", ["po_number"], False, f"PO {d['po_number']} not found in ERP"))
        return out
    out.append(check("po_exists", ["po_number"], po["status"] == "open",
                     f"PO {po['po_number']} found ({po['status']})"))
    if d.get("vendor_name"):
        sim = fuzz.token_set_ratio(d["vendor_name"].lower(), po["vendor_name"].lower())
        out.append(check("po_vendor", ["vendor_name", "po_number"], sim >= 80,
                         f"vendor vs PO vendor '{po['vendor_name']}' similarity {sim:.0f}%", "warning"))
    if d.get(amount_field) is not None:
        ok = d[amount_field] <= po["amount_total"] * 1.02 + ctx.tol
        out.append(check("po_amount", [amount_field, "po_number"], ok,
                         f"{amount_field} {d[amount_field]:.2f} vs PO {po['amount_total']:.2f}"
                         + ("" if ok else " (over PO amount)")))
    return out


def validate_receipt(d, ctx):
    out = _required("receipt", d) + _dates(d, ["date"], ctx)
    out += _lines_math(d, ctx, with_qty=False)
    out += _sum_checks(d, ctx)
    out += [c for c in _qr_cross(d, ctx) if c["id"] in ("qr:total", "qr:currency")]
    return out


def validate_po(d, ctx):
    out = _required("purchase_order", d) + _dates(d, ["order_date"], ctx)
    out += _lines_math(d, ctx)
    lines = d.get("line_items") or []
    if lines and d.get("total") is not None and all(li.get("amount") is not None for li in lines):
        s = sum(li["amount"] for li in lines)
        out.append(check("lines_sum", ["total"], close(s, d["total"], ctx.tol), f"sum of lines {s:.2f} vs total {d['total']:.2f}"))
    return out


def validate_delivery_note(d, ctx):
    out = _required("delivery_note", d) + _dates(d, ["delivery_date"], ctx)
    if d.get("po_number"):
        po = ctx.lookup.get_po(str(d["po_number"]).strip())
        out.append(check("po_exists", ["po_number"], po is not None, "PO found" if po else f"PO {d['po_number']} not in ERP"))
    return out


VALIDATORS: dict[str, Callable[[dict, Ctx], list[dict]]] = {
    "invoice": validate_invoice,
    "receipt": validate_receipt,
    "purchase_order": validate_po,
    "delivery_note": validate_delivery_note,
    "other": lambda d, ctx: [],
}


def validate(doc_type: str, data: dict, lookup: POLookup | None = None, tol: float = 0.02, today: dt.date | None = None,
             qr: dict | None = None, page_text: str | None = None, hidden_text: str | None = None) -> list[dict]:
    from .guard import checks as guard_checks

    ctx = Ctx(tol=tol, lookup=lookup or NullLookup(), today=today or dt.date.today(), qr=qr, page_text=page_text,
              hidden_text=hidden_text)
    return guard_checks(page_text, hidden_text) + VALIDATORS.get(doc_type, VALIDATORS["other"])(data or {}, ctx)


def errors(results: list[dict]) -> list[dict]:
    return [r for r in results if not r["passed"] and r["severity"] == "error"]
