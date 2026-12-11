"""Tesseract word boxes + value normalisation.

OCR here is *not* the extractor. It does three cheap jobs:
  1. find where on the page each extracted value is, so the review UI can highlight it;
  2. "grounding": a value the model returned that appears nowhere on the page is suspicious
     (hallucination / misread) and lowers confidence;
  3. power the Tesseract+regex baseline we compare against.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
from functools import lru_cache

from dateutil import parser as dparser
from PIL import Image
from rapidfuzz import fuzz

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


@lru_cache
def ocr_available() -> bool:
    return pytesseract is not None and shutil.which("tesseract") is not None


def ocr_words(img: Image.Image, lang: str = "eng+deu") -> list[dict]:
    """Words with normalised boxes [x0,y0,x1,y1] in 0..1 and a line key."""
    if not ocr_available():
        return []
    w, h = img.size
    try:
        d = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT, config="--psm 3")
    except pytesseract.TesseractError:
        d = pytesseract.image_to_data(img, lang="eng", output_type=pytesseract.Output.DICT, config="--psm 3")
    out = []
    for i, text in enumerate(d["text"]):
        t = (text or "").strip()
        if not t or float(d["conf"][i]) < 0:
            continue
        x, y, bw, bh = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        out.append(
            {
                "t": t,
                "c": float(d["conf"][i]) / 100.0,
                "b": [x / w, y / h, (x + bw) / w, (y + bh) / h],
                "l": f'{d["block_num"][i]}.{d["par_num"][i]}.{d["line_num"][i]}',
            }
        )
    return out


def pdf_text_words(data: bytes, max_pages: int) -> list[list[dict]]:
    """Words from a born-digital PDF's text layer, in the same shape as `ocr_words`.

    The text layer is exact and free, so it beats OCR whenever a page has one, and it
    keeps grounding working on machines without Tesseract. Pages without a usable text
    layer (scans, rotated pages) come back as [] and fall through to OCR."""
    import pypdfium2 as pdfium

    from .intake import PDFIUM_LOCK

    with PDFIUM_LOCK:
        return _pdf_text_words(pdfium.PdfDocument(data), max_pages)


def _pdf_text_words(pdf, max_pages: int) -> list[list[dict]]:
    out: list[list[dict]] = []
    try:
        for pi in range(min(len(pdf), max_pages)):
            page = pdf[pi]
            if page.get_rotation() % 360:
                out.append([])
                continue
            tp = page.get_textpage()
            try:
                out.append(_textpage_words(tp, *page.get_size(), pi))
            finally:
                tp.close()
    finally:
        pdf.close()
    return out


def _textpage_words(tp, W: float, H: float, pi: int) -> list[dict]:
    """Group characters into words: split on whitespace, line breaks and wide gaps."""
    words: list[dict] = []
    cur: list[tuple] = []  # (char, left, bottom, right, top) in PDF points
    line = 0

    def flush():
        if cur:
            x0, y0 = min(c[1] for c in cur), min(c[2] for c in cur)
            x1, y1 = max(c[3] for c in cur), max(c[4] for c in cur)
            words.append({"t": "".join(c[0] for c in cur), "c": 1.0,
                          "b": [x0 / W, 1 - y1 / H, x1 / W, 1 - y0 / H], "l": f"pdf{pi}.{line}"})
            cur.clear()

    for i in range(tp.count_chars()):
        ch = tp.get_text_range(i, 1)
        if ch == "\n":
            flush()
            line += 1
            continue
        if not ch.strip():
            flush()
            continue
        left, bottom, right, top = tp.get_charbox(i, loose=True)
        if right <= left:
            continue
        if cur and left - cur[-1][3] > 0.5 * (top - bottom):  # wide gap on one line = new word (table columns)
            flush()
        cur.append((ch, left, bottom, right, top))
    flush()
    return words


def words_to_text(words: list[dict]) -> str:
    lines: dict[str, list[str]] = {}
    for wd in words:
        lines.setdefault(wd["l"], []).append(wd["t"])
    return "\n".join(" ".join(v) for v in lines.values())


# ---------------------------------------------------------------- normalisation
_AMT = re.compile(r"[-+]?\d[\d.,' ]*\d|\d")


def amount_candidates(s: str) -> set[float]:
    """All plausible numeric readings of a printed amount ('1.234,50', '1,234.50', '12,5')."""
    out: set[float] = set()
    if s is None:
        return out
    s = str(s).replace(" ", " ")
    for m in _AMT.finditer(s):
        tok = m.group(0).replace(" ", "").replace("'", "")
        neg = tok.startswith("-")
        tok = tok.lstrip("+-")
        variants = []
        if "," in tok and "." in tok:
            dec = "," if tok.rfind(",") > tok.rfind(".") else "."
            th = "." if dec == "," else ","
            variants.append(tok.replace(th, "").replace(dec, "."))
        elif "," in tok:
            variants += [tok.replace(",", "."), tok.replace(",", "")]
        elif "." in tok:
            variants += [tok, tok.replace(".", "")]
        else:
            variants.append(tok)
        for v in variants:
            try:
                f = float(v)
                out.add(round(-f if neg else f, 2))
            except ValueError:
                pass
    return out


def parse_amount(s) -> float | None:
    """Best single reading: the last separator with <=2 trailing digits is the decimal."""
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    m = _AMT.search(str(s))
    if not m:
        return None
    tok = m.group(0).replace(" ", "").replace("'", "")
    last = max(tok.rfind(","), tok.rfind("."))
    if last >= 0 and len(tok) - last - 1 in (1, 2):
        intpart = re.sub(r"[.,]", "", tok[:last])
        tok = f"{intpart}.{tok[last + 1:]}"
    else:
        tok = re.sub(r"[.,]", "", tok)
    try:
        return float(tok)
    except ValueError:
        return None


def date_candidates(s: str) -> set[str]:
    out: set[str] = set()
    if not s:
        return out
    s = str(s).strip()
    for dayfirst in (True, False):
        try:
            d = dparser.parse(s, dayfirst=dayfirst, fuzzy=False, default=dt.datetime(2000, 1, 1))
            out.add(d.date().isoformat())
        except (ValueError, OverflowError, TypeError):
            pass
    return out


def norm_text(s: str) -> str:
    return re.sub(r"[^0-9a-z]+", " ", str(s).lower()).strip()


# ---------------------------------------------------------------- localisation
def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def locate(value, words: list[dict], kind: str = "text") -> tuple[float, list[float] | None]:
    """Find `value` among OCR words. Returns (match score 0..1, bbox or None).

    kind: "amount" (numeric compare), "date" (calendar compare), "id" (exact-ish, spaces
    ignored) or "text" (fuzzy over word windows).
    """
    if value is None or value == "" or not words:
        return 0.0, None
    sval = str(value)
    if kind == "amount":
        target = round(float(value), 2)
        best = (0.0, None)
        for i in range(len(words)):
            for j in range(i, min(i + 3, len(words))):  # amounts can be split '1 234,50'
                span = words[i : j + 1]
                if len({w["l"] for w in span}) > 1:
                    break
                if target in amount_candidates(" ".join(w["t"] for w in span).replace(" ", "")):
                    score = 1.0 if j == i else 0.95
                    if score > best[0]:
                        best = (score, _union([w["b"] for w in span]))
            if best[0] == 1.0:
                break
        return best
    if kind == "date":
        best = (0.0, None)
        for i in range(len(words)):
            for j in range(i, min(i + 3, len(words))):
                span = words[i : j + 1]
                if sval in date_candidates(" ".join(w["t"] for w in span)):
                    return 1.0, _union([w["b"] for w in span])
        return best
    target = norm_text(sval)
    if not target:
        return 0.0, None
    if kind == "id":
        tgt = target.replace(" ", "")
        for n in range(1, 8):
            for i in range(len(words) - n + 1):
                span = words[i : i + n]
                if norm_text(" ".join(w["t"] for w in span)).replace(" ", "") == tgt:
                    return 1.0, _union([w["b"] for w in span])
        # fall through to fuzzy for partial matches
    n_tokens = max(1, len(target.split()))
    best = (0.0, None)
    for n in {max(1, n_tokens - 1), n_tokens, n_tokens + 1}:
        for i in range(len(words) - n + 1):
            span = words[i : i + n]
            if len({w["l"] for w in span}) > 2:
                continue
            sc = fuzz.ratio(target, norm_text(" ".join(w["t"] for w in span))) / 100.0
            if sc > best[0]:
                best = (sc, _union([w["b"] for w in span]))
    return best
