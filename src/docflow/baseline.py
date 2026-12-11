"""Tesseract + regex baseline: the "traditional automation" we compare against.

It is intentionally the kind of thing companies actually run: keyword anchors and
regexes over OCR text. No per-vendor templates (those are what break on layout change).
"""
from __future__ import annotations

import re

from .ocr import date_candidates, parse_amount

AMOUNT_RE = r"[-]?\d{1,3}(?:[.,' ]\d{3})*[.,]\d{2}|\d+[.,]\d{2}"
DATE_RES = [
    r"\d{4}-\d{2}-\d{2}",
    r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}",
    r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}",
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}",
]
DATE_RE = "(" + "|".join(DATE_RES) + ")"
IBAN_RE = r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?)\b"
VATID_RE = r"\b((?:DE|AT|ATU|FR|NL|BE|IT|ES|GB|PL|CHE)[- ]?[0-9A-Z]{8,12}(?:\s?(?:MWST|TVA))?)\b"
CUR = {"€": "EUR", "EUR": "EUR", "$": "USD", "USD": "USD", "£": "GBP", "GBP": "GBP", "CHF": "CHF", "RM": "MYR", "MYR": "MYR"}


def _amounts(line: str) -> list[float]:
    return [a for a in (parse_amount(m) for m in re.findall(AMOUNT_RE, line)) if a is not None]


def _find_after(lines, keys, pattern, prefer_last=True):
    rx = re.compile(keys, re.I)
    for ln in (reversed(lines) if prefer_last else lines):
        if rx.search(ln):
            tail = ln[rx.search(ln).end():]
            m = re.findall(pattern, tail, re.I) or re.findall(pattern, ln, re.I)
            if m:
                return m[-1] if isinstance(m[-1], str) else m[-1][0]
    return None


def _date_near(lines, keys):
    s = _find_after(lines, keys, DATE_RE, prefer_last=False)
    c = sorted(date_candidates(s)) if s else []
    return c[0] if len(c) == 1 else (_iso_dayfirst(s) if s else None)


def _iso_dayfirst(s):
    from dateutil import parser as dp

    try:
        return dp.parse(s, dayfirst=not re.match(r"\d{4}-", s)).date().isoformat()
    except (ValueError, OverflowError):
        return None


def _amount_near(lines, keys, exclude=None):
    rx = re.compile(keys, re.I)
    ex = re.compile(exclude, re.I) if exclude else None
    for ln in reversed(lines):
        if rx.search(ln) and not (ex and ex.search(ln)):
            a = _amounts(ln)
            if a:
                return a[-1]
    return None


def extract_invoice(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    vendor = next((ln for ln in lines[:6] if re.search(r"[A-Za-z]{3}", ln)
                   and not re.search(r"invoice|rechnung|receipt|date|datum|fällig|bill to|:", ln, re.I)), None)
    inv_no = _find_after(lines, r"(invoice|rechnungs?|bill)\s*-?\s*(no|nr|number|nummer|#)\.?", r"\b([A-Z0-9\-/]*\d[A-Z0-9\-/]*)", prefer_last=False)
    iban = re.search(IBAN_RE, text)
    vat = re.search(VATID_RE, text)
    po = _find_after(lines, r"\b(P\.?O\.?|purchase order|bestell(nummer|nr))\s*(no|nr|number|#)?\.?\s*:?", r"\b([A-Z]{0,4}[-/]?\d[A-Z0-9\-/]{3,})", prefer_last=False)
    total = _amount_near(lines, r"(grand total|amount due|total due|gesamtbetrag|total|brutto|summe)", r"sub|netto|zwischen")
    sub = _amount_near(lines, r"(sub\s*total|net amount|netto|zwischensumme|total net)")
    tax = _amount_near(lines, r"(vat|tax|mwst|ust|gst)", r"(vat id|tax id|ust-?id|vat no|vat reg)")
    cur = None
    for k, v in CUR.items():
        if k in text:
            cur = v
            break
    items = []
    num_tok = re.compile(r"^[-]?[\d.,']+%?$")
    for ln in lines:
        if re.search(r"total|summe|vat|tax|mwst|sub|iban|due|betrag\b", ln, re.I):
            continue
        toks = ln.split()
        tail = []
        while toks and num_tok.match(toks[-1].strip("€$£")):
            tail.insert(0, toks.pop().strip("€$£"))
        desc = " ".join(toks).strip()
        if len(tail) < 2 or len(desc) < 3 or not re.search(AMOUNT_RE, tail[-1]):
            continue
        vals = [parse_amount(t.rstrip("%")) for t in tail]
        # trailing numeric columns: [qty] [unit price] [vat%] amount
        qty = vals[0] if len(vals) >= 3 else None
        rate = vals[-2] if len(vals) >= 4 and vals[-2] is not None and vals[-2] <= 30 else None
        price = vals[1] if len(vals) >= 3 else vals[0]
        items.append({"description": desc, "quantity": qty, "unit_price": price, "vat_rate": rate, "amount": vals[-1]})
    if total is None:  # labels and values often land in different OCR blocks: fall back to the largest amount
        allv = [a for ln in lines for a in _amounts(ln)]
        total = max(allv) if allv else None
    return {
        "vendor_name": vendor,
        "vendor_address": None,
        "vendor_vat_id": re.sub(r"[\s-]", "", vat.group(1)) if vat else None,
        "vendor_iban": re.sub(r"\s", "", iban.group(1)) if iban else None,
        "customer_name": None,
        "invoice_number": inv_no,
        "invoice_date": _date_near(lines, r"(invoice date|date of issue|rechnungsdatum)")
        or _date_near([ln for ln in lines if not re.search(r"due|fällig", ln, re.I)], r"(datum|date)"),
        "due_date": _date_near(lines, r"(due|fällig|faellig|payable by)"),
        "po_number": po,
        "currency": cur,
        "line_items": items,
        "subtotal": sub,
        "tax_amount": tax,
        "total": total,
    }


def extract_receipt(text: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    vendor = next((ln for ln in lines[:4] if re.search(r"[A-Za-z]{3}", ln)), None)
    m = re.search(DATE_RE, text)
    return {
        "vendor_name": vendor,
        "vendor_address": " ".join(lines[1:3]) if len(lines) > 2 else None,
        "date": _iso_dayfirst(m.group(1)) if m else None,
        "currency": next((v for k, v in CUR.items() if k in text), None),
        "line_items": [],
        "subtotal": _amount_near(lines, r"(sub\s*total|net)"),
        "tax_amount": _amount_near(lines, r"(gst|vat|tax|sst)", r"(gst id|reg)"),
        "total": _amount_near(lines, r"(total|amount|jumlah|grand)", r"sub|excl|qty"),
    }


def classify(text: str) -> tuple[str, float]:
    t = text.lower()
    scores = {
        "invoice": sum(k in t for k in ["invoice", "rechnung", "iban", "due date", "vat", "bill to", "payment terms"]),
        "receipt": sum(k in t for k in ["receipt", "cashier", "change", "cash", "thank you", "tunai", "gst", "qty"]),
        "purchase_order": sum(k in t for k in ["purchase order", "bestellung", "ship to", "order date", "buyer"]) * 1.5,
        "delivery_note": sum(k in t for k in ["delivery note", "lieferschein", "packing slip", "delivered", "received by"]) * 1.5,
    }
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "other", 0.3
    tot = sum(scores.values())
    return best, round(min(0.95, scores[best] / tot), 2)


EXTRACTORS = {"invoice": extract_invoice, "receipt": extract_receipt}
