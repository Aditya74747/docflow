"""Synthetic invoices with exact ground truth, in several layouts and locales, optionally
degraded to look like phone photos (perspective, rotation, blur, shadow, JPEG).

Use for smoke tests and a quick eval when public data isn't handy. Do not report
headline numbers on synthetic data alone: use SROIE/CORD/your own docs for that.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import random
import string
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

VENDORS = [
    ("Müller Bürotechnik GmbH", "Hauptstraße 12, 80331 München", "DE", "de"),
    ("Nordwind Logistik AG", "Am Hafen 3, 20457 Hamburg", "DE", "de"),
    ("Brightline Office Supplies Ltd", "14 King Street, Manchester M2 4LQ", "GB", "en_gb"),
    ("Kestrel Engineering Ltd", "Unit 5, Riverside Park, Leeds LS1 4AP", "GB", "en_gb"),
    ("Acme Industrial Parts Inc.", "500 Market St, San Francisco, CA 94105", "US", "en_us"),
    ("Van der Berg Techniek B.V.", "Keizersgracht 88, 1015 CT Amsterdam", "NL", "en_eu"),
]
CUSTOMERS = ["Hoffmann Maschinenbau KG", "Globex Retail GmbH", "Initech Services Ltd", "Stark Components BV"]
ITEMS = [
    ("A4 copy paper, 80g, box of 5 reams", 18, 32), ("Laser toner cartridge black", 45, 120),
    ("Hex bolt M8x40 zinc (100 pcs)", 6, 15), ("Pallet transport Hamburg-Munich", 180, 420),
    ("Maintenance call-out, 2h", 95, 190), ("Industrial bearing 6204-2RS", 4, 11),
    ("Safety gloves size L (pair)", 2, 6), ("Software licence, 12 months", 240, 900),
    ("Cable tray 60x300mm, 3m", 22, 48), ("Consulting hours", 85, 150),
]
VAT = {"DE": [19, 7], "GB": [20], "US": [0], "NL": [21, 9]}
CUR = {"DE": "EUR", "GB": "GBP", "US": "USD", "NL": "EUR"}
SYM = {"EUR": "€", "GBP": "£", "USD": "$"}
BANK = {"DE": ("DE", "37040044", 10), "GB": ("GB", "NWBK601613", 8), "NL": ("NL", "ABNA", 10)}


def make_iban(country: str, bban: str) -> str:
    num = "".join(str(int(c, 36)) for c in bban + country + "00")
    chk = 98 - int(num) % 97
    return f"{country}{chk:02d}{bban}"


def vendor_iban(vendor: str, country: str) -> str | None:
    """Each vendor has one bank account (deterministic), like in a real vendor master."""
    if country not in BANK:
        return None
    c, prefix, n = BANK[country]
    vr = random.Random(vendor)
    return make_iban(c, prefix + "".join(vr.choices(string.digits, k=n)))


def vendor_master() -> list[dict]:
    return [{"name": v, "vat_id": None, "iban": vendor_iban(v, c)} for v, _, c, _ in VENDORS]


def de_vat_check_digit(d8: str) -> str:
    """ISO 7064 MOD 11,10 check digit of a German USt-IdNr."""
    p = 10
    for ch in d8:
        s = (int(ch) + p) % 10 or 10
        p = (2 * s) % 11
    return str((11 - p) % 10)


def _vat_id(country, rnd):
    if country == "DE":
        # draw 9 digits (keeps the random stream, and so every existing eval set, unchanged)
        # and replace the last one by the real check digit
        d = "".join(rnd.choices(string.digits, k=9))
        return "DE" + d[:8] + de_vat_check_digit(d[:8])
    if country == "GB":
        return "GB" + "".join(rnd.choices(string.digits, k=9))
    if country == "NL":
        return "NL" + "".join(rnd.choices(string.digits, k=9)) + "B01"
    return None


def fmt_amount(x: float, loc: str) -> str:
    s = f"{x:,.2f}"
    if loc == "de" or loc == "en_eu":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s


def fmt_date(d: dt.date, loc: str) -> str:
    if loc == "de":
        return d.strftime("%d.%m.%Y")
    if loc == "en_gb":
        return d.strftime("%d %b %Y")
    if loc == "en_us":
        return d.strftime("%b %d, %Y")
    return d.strftime("%d-%m-%Y")


LABELS = {
    "de": dict(title="RECHNUNG", no="Rechnungsnummer", date="Rechnungsdatum", due="Fällig am", po="Bestellnummer",
               desc="Beschreibung", qty="Menge", price="Einzelpreis", vat="USt %", amt="Betrag", sub="Zwischensumme (netto)",
               tax="Umsatzsteuer", total="Gesamtbetrag", bill="Rechnung an", vatid="USt-IdNr."),
    "en": dict(title="INVOICE", no="Invoice No.", date="Invoice Date", due="Due Date", po="PO Number",
               desc="Description", qty="Qty", price="Unit Price", vat="VAT %", amt="Amount", sub="Subtotal",
               tax="VAT", total="Total Due", bill="Bill To", vatid="VAT Reg No."),
}


def make_invoice(seed: int, po_numbers: list[str] | None = None, today: dt.date | None = None):
    """`today` (demo data): issue dates fall in the last three weeks, so due dates lie ahead
    and the payment plan has something to schedule. The random stream is the same either way."""
    rnd = random.Random(seed)
    vendor, addr, country, loc = rnd.choice(VENDORS)
    lab = LABELS["de" if loc == "de" else "en"]
    cur = CUR[country]
    rates = VAT[country]
    offset = rnd.randint(0, 600)
    d = dt.date(2025, 1, 1) + dt.timedelta(days=offset) if today is None else today - dt.timedelta(days=offset % 21)
    due = d + dt.timedelta(days=rnd.choice([14, 30, 45]))
    lines = []
    for _ in range(rnd.randint(1, 7)):
        desc, lo, hi = rnd.choice(ITEMS)
        q = rnd.choice([1, 1, 2, 3, 5, 10, 12, 25])
        p = round(rnd.uniform(lo, hi), 2)
        r = rnd.choice(rates)
        lines.append({"description": desc, "quantity": float(q), "unit_price": p, "vat_rate": float(r), "amount": round(q * p, 2)})
    sub = round(sum(li["amount"] for li in lines), 2)
    tax = round(sum(li["amount"] * li["vat_rate"] / 100 for li in lines), 2)
    total = round(sub + tax, 2)
    iban = vendor_iban(vendor, country)
    inv_no = rnd.choice(["INV-", "RE-", "", "2025/"]) + str(rnd.randint(10000, 99999))
    # po_numbers: {vendor_name: po_number}; ~8% quote a PO that isn't in the ERP
    po = None
    if po_numbers and rnd.random() < 0.6:
        po = po_numbers.get(vendor) if rnd.random() > 0.08 else "PO-9999999"
    gt = {
        "vendor_name": vendor, "vendor_address": addr, "vendor_vat_id": _vat_id(country, rnd), "vendor_iban": iban,
        "customer_name": rnd.choice(CUSTOMERS), "invoice_number": inv_no, "invoice_date": d.isoformat(),
        "due_date": due.isoformat(), "po_number": po, "currency": cur, "line_items": lines,
        "subtotal": sub, "tax_amount": tax, "total": total,
    }
    return gt, loc, lab, rnd


def _draw_qr(c, payload: str, x: float, y: float, size: float) -> None:
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    w = QrCodeWidget(payload, barLevel="M")
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def render_pdf(gt, loc, lab, rnd, payment_qr: bool = False) -> bytes:
    """payment_qr: print an EPC GiroCode (SEPA QR) for EUR invoices with an IBAN. Off by
    default so the benchmark sets render exactly as before."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    W, H = A4
    font = rnd.choice(["Helvetica", "Times-Roman", "Courier"])
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]
    layout = rnd.randint(0, 2)
    sym = SYM.get(gt["currency"], "")
    A = lambda x: fmt_amount(x, loc)  # noqa: E731
    # header
    hx = 40 if layout != 1 else W - 300
    c.setFont(bold, 16)
    c.drawString(hx, H - 60, gt["vendor_name"])
    c.setFont(font, 9)
    c.drawString(hx, H - 75, gt["vendor_address"])
    if gt["vendor_vat_id"]:
        c.drawString(hx, H - 87, f'{lab["vatid"]} {gt["vendor_vat_id"]}')
    tx = W - 200 if layout != 1 else 40
    c.setFont(bold, 20)
    c.drawString(tx, H - 130, lab["title"])
    c.setFont(font, 10)
    meta = [(lab["no"], gt["invoice_number"]), (lab["date"], fmt_date(dt.date.fromisoformat(gt["invoice_date"]), loc)),
            (lab["due"], fmt_date(dt.date.fromisoformat(gt["due_date"]), loc))]
    if gt["po_number"]:
        meta.append((lab["po"], gt["po_number"]))
    for i, (k, v) in enumerate(meta):
        c.drawString(tx, H - 150 - i * 14, f"{k}: {v}")
    bx = 40 if layout != 1 else W - 220
    c.setFont(bold, 10)
    c.drawString(bx, H - 150, lab["bill"])
    c.setFont(font, 10)
    c.drawString(bx, H - 164, gt["customer_name"])
    # table
    y = H - 240
    cols = [40, 300, 350, 430, 480] if layout != 2 else [40, 280, 340, 420, 475]
    c.setFont(bold, 9)
    for x, t in zip(cols, [lab["desc"], lab["qty"], lab["price"], lab["vat"], lab["amt"]]):
        c.drawString(x, y, t)
    c.line(40, y - 4, W - 40, y - 4)
    c.setFont(font, 9)
    for li in gt["line_items"]:
        y -= 16
        c.drawString(cols[0], y, li["description"][:44])
        c.drawRightString(cols[1] + 25, y, f'{li["quantity"]:g}')
        c.drawRightString(cols[2] + 60, y, A(li["unit_price"]))
        c.drawRightString(cols[3] + 30, y, f'{li["vat_rate"]:g}')
        c.drawRightString(W - 45, y, A(li["amount"]))
        if layout == 2:
            c.setStrokeGray(0.8)
            c.line(40, y - 4, W - 40, y - 4)
            c.setStrokeGray(0)
    y -= 30
    for k, v, b in [(lab["sub"], gt["subtotal"], False), (lab["tax"], gt["tax_amount"], False), (lab["total"], gt["total"], True)]:
        c.setFont(bold if b else font, 11 if b else 10)
        c.drawString(330, y, k)
        c.drawRightString(W - 45, y, f"{A(v)} {sym}" if loc == "de" else f"{sym}{A(v)}")
        y -= 16
    if gt["vendor_iban"]:
        c.setFont(font, 9)
        ib = gt["vendor_iban"]
        c.drawString(40, 80, "IBAN: " + " ".join(ib[i:i + 4] for i in range(0, len(ib), 4)))
        if payment_qr and gt["currency"] == "EUR":
            from .payqr import epc_payload

            _draw_qr(c, epc_payload(gt["vendor_name"], ib, gt["total"], "EUR", text=str(gt["invoice_number"])), W - 135, 30, 90)
            c.setFont(font, 7)
            c.drawString(W - 135, 24, "GiroCode")
    c.setFont(font, 8)
    c.drawString(40, 60, "Thank you for your business." if loc != "de" else "Vielen Dank für Ihren Auftrag.")
    c.showPage()
    c.save()
    return buf.getvalue()


def phone_photo(img: Image.Image, rnd: random.Random, strength: float = 1.0) -> Image.Image:
    """Make a clean render look like a hand-held phone photo of a printed page."""
    img = img.convert("RGB")
    w, h = img.size
    pad = int(0.08 * max(w, h))
    bg = Image.new("RGB", (w + 2 * pad, h + 2 * pad), tuple(rnd.randint(60, 140) for _ in range(3)))
    bg.paste(img, (pad, pad))
    img = bg
    W, H = img.size
    j = lambda: rnd.uniform(-0.04, 0.04) * strength * W  # noqa: E731
    src = [(0, 0), (W, 0), (W, H), (0, H)]
    dst = [(j(), j()), (W + j(), j()), (W + j(), H + j()), (j(), H + j())]
    coeffs = _perspective_coeffs(dst, src)
    img = img.transform((W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=(90, 90, 90))
    img = img.rotate(rnd.uniform(-3, 3) * strength, resample=Image.BICUBIC, expand=False, fillcolor=(90, 90, 90))
    arr = np.asarray(img).astype(np.float32)
    gx = np.linspace(rnd.uniform(0.55, 0.85), rnd.uniform(0.95, 1.1), W)[None, :, None]
    gy = np.linspace(rnd.uniform(0.9, 1.05), rnd.uniform(0.7, 1.0), H)[:, None, None]
    arr = arr * (1 - strength * (1 - gx * gy))  # uneven lighting / shadow
    arr += np.random.default_rng(rnd.randint(0, 10**6)).normal(0, 6 * strength, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    img = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0.4, 1.3) * strength))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=rnd.randint(45, 75))
    return Image.open(io.BytesIO(buf.getvalue()))


DAMAGE_KINDS = ("stain", "crease", "fade", "specks", "torn_corner", "water", "tilt")


def damage(img: Image.Image, rnd: random.Random, kinds=None, strength: float = 1.0) -> Image.Image:
    """Simulate a physically damaged paper document: coffee stains, fold creases, faded
    toner, dust/specks, a torn-off corner, a water-blurred patch, a crooked scan.
    ``kinds=None`` picks 2-4 at random. Torn corners and water patches destroy what is
    under them, so expect those fields to need review, not to be recovered."""
    kinds = list(kinds) if kinds is not None else rnd.sample(DAMAGE_KINDS, rnd.randint(2, 4))
    img = img.convert("RGB")
    W, H = img.size
    arr = np.asarray(img).astype(np.float32)
    nrng = np.random.default_rng(rnd.randint(0, 10**6))
    yy, xx = np.mgrid[0:H, 0:W]
    if "fade" in kinds:  # worn toner: ink drifts towards paper grey, unevenly across the page
        lift = (0.35 + 0.3 * rnd.random()) * strength * np.linspace(rnd.uniform(0.5, 1), rnd.uniform(0.5, 1), W)[None, :, None]
        arr = arr + (235 - arr) * lift
    if "stain" in kinds:  # translucent brown blots with a darker drying ring
        for _ in range(rnd.randint(1, 3)):
            cx, cy, r = rnd.uniform(0.15, 0.85) * W, rnd.uniform(0.15, 0.85) * H, rnd.uniform(0.07, 0.16) * max(W, H)
            d = np.sqrt((xx - cx) ** 2 + ((yy - cy) * rnd.uniform(0.8, 1.2)) ** 2) / r
            a = (np.clip(1 - d, 0, 1) ** 0.4 * 0.35 + np.exp(-((d - 1) ** 2) / 0.004) * 0.35) * strength
            arr = arr * (1 - a[..., None] * (1 - np.array([0.78, 0.6, 0.38]))[None, None, :])
    if "crease" in kinds:  # fold line: dark seam with a shaded side
        horiz = rnd.random() < 0.6
        pos = rnd.uniform(0.3, 0.7) * (H if horiz else W)
        dist = (yy if horiz else xx) - pos
        shade = 1 - (0.45 * np.exp(-(dist ** 2) / 6.0) + 0.12 * np.exp(-np.clip(dist, 0, None) / 40.0)) * strength
        arr = arr * shade[..., None]
    if "specks" in kinds:  # dust, toner dots, paper fibres
        n = int(W * H * 0.0015 * strength)
        ys, xs = nrng.integers(0, H, n), nrng.integers(0, W, n)
        arr[ys, xs] = nrng.choice([20.0, 255.0], size=(n, 1))
    img = Image.fromarray(np.clip(arr + nrng.normal(0, 3, arr.shape), 0, 255).astype(np.uint8))
    if "water" in kinds:  # a wet patch: ink bleeds and blurs locally
        bw, bh = int(W * rnd.uniform(0.2, 0.35)), int(H * rnd.uniform(0.08, 0.15))
        x0, y0 = rnd.randint(0, W - bw), rnd.randint(0, H - bh)
        box = (x0, y0, x0 + bw, y0 + bh)
        img.paste(img.crop(box).filter(ImageFilter.GaussianBlur(2.2 * strength)), box[:2])
    if "torn_corner" in kinds:  # a corner ripped off: whatever was there is gone
        cw, ch = int(W * rnd.uniform(0.1, 0.2)), int(H * rnd.uniform(0.06, 0.12))
        corner = rnd.choice(["tl", "tr", "bl", "br"])
        cx, cy = (0 if corner[1] == "l" else W), (0 if corner[0] == "t" else H)
        sx, sy = (1 if corner[1] == "l" else -1), (1 if corner[0] == "t" else -1)
        pts = [(cx, cy), (cx + sx * cw, cy)]
        for k in range(1, 6):  # ragged tear edge
            pts.append((cx + sx * cw * (1 - k / 6) + rnd.uniform(-8, 8), cy + sy * ch * k / 6 + rnd.uniform(-8, 8)))
        pts.append((cx, cy + sy * ch))
        ImageDraw.Draw(img).polygon(pts, fill=(70, 70, 75))
    if "tilt" in kinds:
        img = img.rotate(rnd.choice([-1, 1]) * rnd.uniform(1.5, 5.0) * strength, resample=Image.BICUBIC,
                         expand=True, fillcolor=(250, 250, 250))
    return img


def _perspective_coeffs(src, dst):
    m = []
    for (x, y), (u, v) in zip(src, dst):
        m.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        m.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    A = np.array(m, dtype=np.float64)
    B = np.array(dst, dtype=np.float64).reshape(8)
    return np.linalg.solve(A, B).tolist()


def generate(out: Path, n: int, photo_frac: float = 0.4, seed: int = 0, po_numbers=None,
             today: dt.date | None = None, payment_qr: bool = False, damaged_frac: float = 0.0) -> list[dict]:
    """damaged_frac: share of documents rendered as damaged paper scans (see ``damage``).
    Drawn from a separate random stream, so the default output is unchanged."""
    import pypdfium2 as pdfium

    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i in range(n):
        gt, loc, lab, rnd = make_invoice(seed * 100000 + i, po_numbers, today)
        pdf = render_pdf(gt, loc, lab, rnd, payment_qr)
        drnd = random.Random(f"damage-{seed}-{i}")
        if damaged_frac and drnd.random() < damaged_frac:
            from .intake import PDFIUM_LOCK

            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(pdf)
                page = doc[0].render(scale=2.2).to_pil()
                doc.close()
            fn = f"inv_{i:04d}_damaged.jpg"
            damage(page, drnd).save(out / fn, quality=85)
            kind = "damaged"
        elif rnd.random() < photo_frac:
            from .intake import PDFIUM_LOCK

            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(pdf)
                page = doc[0].render(scale=2.2).to_pil()
                doc.close()
            fn = f"inv_{i:04d}_photo.jpg"
            phone_photo(page, rnd, rnd.uniform(0.6, 1.0)).save(out / fn, quality=80)
            kind = "photo"
        else:
            fn = f"inv_{i:04d}.pdf"
            (out / fn).write_bytes(pdf)
            kind = "pdf"
        (out / (fn + ".json")).write_text(json.dumps(gt, indent=1, ensure_ascii=False), encoding="utf-8")
        manifest.append({"file": fn, "kind": kind, "doc_type": "invoice", "gt": gt})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    return manifest
