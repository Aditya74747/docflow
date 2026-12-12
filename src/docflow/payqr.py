"""Payment QR codes: Swiss QR-bill (SPC 0200) and EPC / GiroCode (SEPA credit transfer).

Many European invoices carry a machine-readable QR with the payee IBAN, amount and
reference. The issuer's software wrote it, so it is an independent second reading of
the payment fields: if the VLM's IBAN or total disagrees with the QR, one of them is
wrong (a misread, or a tampered document). When they agree, the fields are corroborated
as strongly as by arithmetic.

We do NOT feed the QR into the model prompt. If we did, the model would copy it and the
cross-check would become circular.
"""
from __future__ import annotations

import logging
import re

from PIL import Image

log = logging.getLogger("docflow.payqr")

try:
    import numpy as np
    import zxingcpp
except ImportError:  # pragma: no cover
    zxingcpp = None


def _clean_iban(s: str | None) -> str | None:
    s = re.sub(r"\s+", "", s or "").upper()
    return s or None


def _amount(s: str | None) -> float | None:
    try:
        return round(float(s), 2) if s not in (None, "") else None
    except ValueError:
        return None


def parse_swiss_qr(text: str) -> dict | None:
    """SPC 0200 payload (Swiss Payment Standards, Implementation Guidelines QR-bill)."""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    if len(lines) < 31 or lines[0] != "SPC" or not lines[1].startswith("02"):
        return None
    return {
        "format": "swiss_qr",
        "iban": _clean_iban(lines[3]),
        "creditor_name": lines[5] or None,
        "creditor_country": lines[10] or None,
        "amount": _amount(lines[18]),
        "currency": lines[19] or None,
        "reference_type": lines[27] or None,  # QRR | SCOR | NON
        "reference": re.sub(r"\s+", "", lines[28]) or None,
        "message": lines[29] or None,
    }


def parse_epc_qr(text: str) -> dict | None:
    """EPC069-12 'GiroCode' payload (SEPA credit transfer), versions 001 and 002."""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    if len(lines) < 7 or lines[0] != "BCD" or lines[3] != "SCT":
        return None
    raw_amt = lines[7] if len(lines) > 7 else ""
    cur, amt = (raw_amt[:3], raw_amt[3:]) if re.fullmatch(r"[A-Z]{3}\d+(\.\d{1,2})?", raw_amt or "") else (None, None)
    ref = lines[9] if len(lines) > 9 else ""
    return {
        "format": "epc",
        "iban": _clean_iban(lines[6]),
        "creditor_name": lines[5] or None,
        "creditor_country": None,
        "amount": _amount(amt),
        "currency": cur,
        "reference_type": "SCOR" if ref.upper().startswith("RF") else ("NON" if not ref else "OTHER"),
        "reference": re.sub(r"\s+", "", ref) or None,
        "message": (lines[10] if len(lines) > 10 else "") or None,
    }


def parse_payment_qr(text: str) -> dict | None:
    if not text:
        return None
    return parse_swiss_qr(text) or parse_epc_qr(text)


def available() -> bool:
    return zxingcpp is not None


def _read(img: Image.Image) -> dict | None:
    try:
        results = zxingcpp.read_barcodes(np.asarray(img), formats=zxingcpp.BarcodeFormat.QRCode)
    except Exception as e:  # noqa: BLE001  (decoder bugs must never fail a document)
        log.debug("qr decode failed: %s", e)
        return None
    for r in results:
        parsed = parse_payment_qr(r.text)
        if parsed:
            return parsed
    return None


def decode_payment_qr(pages: list[Image.Image], enhance: bool = True) -> dict | None:
    """Scan the pages for a payment QR. Bottom half first (where QR-bills live), then the
    full page, then a 2x upscale for small codes on phone photos. If none is found and
    ``enhance`` is on, retry on cleaned-up copies (stained, faded or speckled codes).
    QR codes carry their own error correction, so a partly damaged code often still reads."""
    if zxingcpp is None:
        return None
    for img in pages:
        g = img.convert("L")
        w, h = g.size
        for c in (g.crop((0, h // 2, w, h)), g, g.resize((w * 2, h * 2), Image.LANCZOS)):
            if found := _read(c):
                return found
    if enhance:
        from .enhance import variants

        for img in pages:
            for _, v in variants(img):
                if found := _read(v):
                    return found
    return None


# ---------------------------------------------------------------- payload builders (synthetic data, tests)
def epc_payload(name: str, iban: str, amount: float, currency: str = "EUR", reference: str = "", text: str = "") -> str:
    return "\n".join(["BCD", "002", "1", "SCT", "", name[:70], iban, f"{currency}{amount:.2f}", "", reference, text])


def swiss_payload(name: str, iban: str, amount: float, currency: str = "CHF", ref_type: str = "NON",
                  reference: str = "", country: str = "CH") -> str:
    creditor = ["S", name, "", "", "4000", "Basel", country]
    empty7 = [""] * 7
    return "\n".join(["SPC", "0200", "1", iban, *creditor, *empty7, f"{amount:.2f}", currency, *empty7,
                      ref_type, reference, "", "EPD"])
