"""Tesseract word boxes + value normalisation.

OCR here is *not* the extractor. It does three cheap jobs:
  1. find where on the page each extracted value is, so the review UI can highlight it;
  2. "grounding": a value the model returned that appears nowhere on the page is suspicious
     (hallucination / misread) and lowers confidence;
  3. power the Tesseract+regex baseline we compare against.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
from functools import lru_cache

from dateutil import parser as dparser
from PIL import Image
from rapidfuzz import fuzz

log = logging.getLogger("docflow.ocr")

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


# Where installers put Tesseract when it is not on PATH (a terminal opened before the
# install does not see PATH changes; the Windows installer may not touch PATH at all).
_TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
    "/opt/homebrew/bin/tesseract",
    "/usr/local/bin/tesseract",
]


@lru_cache
def ocr_available() -> bool:
    if pytesseract is None:
        return False
    cmd = os.environ.get("DOCFLOW_TESSERACT_CMD") or shutil.which("tesseract")
    cmd = cmd or next((p for p in _TESSERACT_PATHS if os.path.isfile(p)), None)
    if not cmd:
        return False
    pytesseract.pytesseract.tesseract_cmd = cmd
    return True


@lru_cache
def ocr_lang(wanted: str = "eng+deu") -> str:
    """The wanted languages that are actually installed (a default Windows install only has
    English; add German with the installer's language option or a deu.traineddata file)."""
    try:
        have = set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001
        return "eng"
    langs = [lang for lang in wanted.split("+") if lang in have]
    missing = [lang for lang in wanted.split("+") if lang not in have]
    if missing:
        log.warning("Tesseract language data missing: %s (German umlauts read worse without deu)", ", ".join(missing))
    return "+".join(langs) or "eng"


def ocr_words(img: Image.Image, lang: str = "eng+deu") -> list[dict]:
    """Words with normalised boxes [x0,y0,x1,y1] in 0..1 and a line key."""
    if not ocr_available():
        return []
    w, h = img.size
    for attempt in (1, 2):  # a crashed or killed tesseract process costs one page, never the document
        try:
            d = pytesseract.image_to_data(img, lang=ocr_lang(lang), output_type=pytesseract.Output.DICT, config="--psm 3")
            break
        except (pytesseract.TesseractError, RuntimeError, OSError) as e:
            log.warning("tesseract failed (attempt %d): %s", attempt, e)
    else:
        return []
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


def read_score(words: list[dict]) -> float:
    """How well a page was read: confidence mass of real words (single characters are
    mostly specks and stain edges that OCR mistakes for letters)."""
    return sum(w["c"] for w in words if w["c"] >= 0.5 and len(w["t"]) > 1)


def reads_well(words: list[dict]) -> bool:
    real = [w for w in words if len(w["t"]) > 1]
    return len(real) >= 15 and sum(w["c"] for w in real) / len(real) >= 0.80


def _merge_missing(base: list[dict], extra: list[dict], tag: str) -> list[dict]:
    """Add the words of a second reading that the first one missed entirely (no box of the
    first reading covers their centre). Line keys are tagged so lines never interleave."""
    def covered(w):
        cx, cy = (w["b"][0] + w["b"][2]) / 2, (w["b"][1] + w["b"][3]) / 2
        return any(b["b"][0] <= cx <= b["b"][2] and b["b"][1] <= cy <= b["b"][3] for b in base)

    added = [{**w, "l": f"{tag}:{w['l']}"} for w in extra if w["c"] >= 0.5 and not covered(w)]
    return base + added


def ocr_words_robust(img: Image.Image, enhance: bool = True) -> tuple[list[dict], str]:
    """OCR that copes with damaged pages. Reads the page as is; if that reads poorly
    (stains, fading, fold shadows, specks, blur), retries on cleaned-up copies and keeps
    whichever reading is best. Even when the page as a whole reads well, a damaged page
    is read a second time from the cleaned copy and any words the first pass dropped (a
    faded footer, a line under a stain) are merged in. Returns the words and which
    version they came from. Boxes are normalised, so they line up with the original page."""
    words = ocr_words(img)
    if not enhance or not ocr_available():
        return words, "original"
    from .enhance import assess, clean, variants

    if reads_well(words):
        if not assess(img)["issues"]:
            return words, "original"
        merged = _merge_missing(words, ocr_words(clean(img)), "cleaned")
        return merged, ("original+cleaned" if len(merged) > len(words) else "original")

    best, best_name, best_score = words, "original", read_score(words)
    for name, v in variants(img):
        w = ocr_words(v)
        sc = read_score(w)
        if sc > best_score * 1.05:
            best, best_name, best_score = w, name, sc
        if reads_well(best):
            break
    return best, best_name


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
    from .guard import char_suspect

    cur: list[tuple] = []  # (char, left, bottom, right, top, suspect) in PDF points
    line = 0

    def flush():
        if cur:
            x0, y0 = min(c[1] for c in cur), min(c[2] for c in cur)
            x1, y1 = max(c[3] for c in cur), max(c[4] for c in cur)
            w = {"t": "".join(c[0] for c in cur), "c": 1.0, "b": [x0 / W, 1 - y1 / H, x1 / W, 1 - y0 / H], "l": f"pdf{pi}.{line}"}
            if sum(c[5] for c in cur) * 2 > len(cur):  # invisible/white/tiny: checked against the render later
                w["suspect"] = True
            words.append(w)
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
        cur.append((ch, left, bottom, right, top, char_suspect(tp, i)))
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
