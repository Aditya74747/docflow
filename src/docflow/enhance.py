"""Make damaged pages readable: stains, shadows, folds, fading, specks, skew.

Real documents arrive coffee-stained, creased, faded, photographed at an angle or under
a desk lamp. None of that should stop extraction. This module does cheap, classical
image cleanup (numpy + Pillow, no extra dependencies):

- ``assess``   : a few quality numbers and plain-language issues for the audit log;
- ``deskew``   : straightens a tilted scan or photo (projection-profile search);
- ``clean``    : flattens uneven background (stains, shadows, folds), stretches contrast
                 (fading) and removes specks;
- ``binarize`` : local-threshold black/white version for the worst pages;
- ``variants`` : the cleaned versions OCR and the QR decoder retry on when the original
                 page reads poorly.

The stored page the reviewer sees (and the VLM reads) is the original, only
straightened: VLMs cope with damage better than OCR does, and the reviewer should
see the document as it really is.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter, ImageOps

WHITE = 255


def _gray(img: Image.Image) -> Image.Image:
    return img if img.mode == "L" else img.convert("L")


def _small(g: Image.Image, side: int = 800) -> Image.Image:
    if max(g.size) <= side:
        return g
    f = side / max(g.size)
    return g.resize((max(1, int(g.width * f)), max(1, int(g.height * f))), Image.BILINEAR)


# ---------------------------------------------------------------- quality
def assess(img: Image.Image) -> dict:
    """Quality numbers on a 0..1 scale (higher is better) plus readable issues."""
    a = np.asarray(_small(_gray(img)), dtype=np.float32)
    # ink covers only a few % of a page: compare the darkest 0.5% (ink) with the paper
    ink, p50, paper = np.percentile(a, [0.5, 50, 90])
    contrast = float((paper - ink) / 255.0)
    # sharpness: variance of a Laplacian, squashed to 0..1 (crisp text ~ 1, heavy blur ~ 0)
    lap = a[1:-1, 1:-1] * 4 - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    sharpness = float(min(1.0, lap.var() / 1500.0))
    # unevenness: how much the background brightness varies across the page (stains, shadow)
    bg = np.asarray(_small(_gray(img), 64).filter(ImageFilter.MaxFilter(5)), dtype=np.float32)
    unevenness = float(min(1.0, (np.percentile(bg, 95) - np.percentile(bg, 5)) / 128.0))
    issues = []
    # thresholds calibrated on synthetic pages: clean 0.55-0.65 contrast, unevenness <= 0.03
    if contrast < 0.47:
        issues.append("faded / low contrast")
    if sharpness < 0.12:
        issues.append("blurry")
    if unevenness > 0.1:
        issues.append("stains, folds or uneven lighting")
    if p50 < 110:
        issues.append("dark")
    return {"contrast": round(contrast, 3), "sharpness": round(sharpness, 3),
            "unevenness": round(unevenness, 3), "issues": issues}


# ---------------------------------------------------------------- skew
def _ink(g: Image.Image) -> Image.Image:
    """Dark-on-light ink mask (1 = ink) of a downscaled page, background-normalised so a
    shadow or stain does not count as ink."""
    s = _small(g)
    flat = _flatten(s)
    a = np.asarray(flat, dtype=np.float32)
    return Image.fromarray(((a < 160) * 255).astype(np.uint8))


def _profile_score(mask: Image.Image, angle: float) -> float:
    r = mask.rotate(angle, resample=Image.NEAREST, expand=False, fillcolor=0)
    rows = np.asarray(r, dtype=np.float32).sum(axis=1)
    return float(np.square(np.diff(rows)).sum())


def estimate_skew(img: Image.Image, max_angle: float = 8.0) -> tuple[float, float]:
    """Rotation (degrees, PIL convention) that makes text lines horizontal, and how much
    better than no rotation it scores (1.0 = no gain). Text lines give sharp peaks in the
    row-sum profile only when they are level."""
    mask = _ink(_gray(img))
    if np.asarray(mask).mean() < 0.5:  # blank page: nothing to align
        return 0.0, 1.0
    base = _profile_score(mask, 0.0) or 1.0
    best = max(np.arange(-max_angle, max_angle + 0.01, 0.5), key=lambda t: _profile_score(mask, t))
    fine = max(np.arange(best - 0.5, best + 0.51, 0.1), key=lambda t: _profile_score(mask, t))
    return round(float(fine), 2), _profile_score(mask, fine) / base


def deskew(img: Image.Image, min_angle: float = 0.4, min_gain: float = 1.15) -> tuple[Image.Image, float]:
    """Straighten the page if it is clearly tilted. Returns the image and the angle applied."""
    angle, gain = estimate_skew(img)
    if abs(angle) < min_angle or gain < min_gain:
        return img, 0.0
    # fill the new corners with the paper colour: pure white next to grey paper would read
    # as a dark edge to the background flattening
    paper = tuple(int(v) for v in np.percentile(np.asarray(img).reshape(-1, len(img.getbands())), 90, axis=0))
    fill = paper if img.mode == "RGB" else paper[0]
    return img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=fill), angle


# ---------------------------------------------------------------- cleanup
def _flatten(g: Image.Image) -> Image.Image:
    """Divide by an estimate of the paper background: stains, shadows, folds and uneven
    lighting become white paper again, while text stays darker than its surroundings."""
    w, h = g.size
    # The window only has to be wider than a pen/toner stroke: then the max finds paper
    # between strokes, yet still follows a stain ring or fold shadow, which are wider.
    win = max(9, min(w, h) // 80)
    small = g.resize((max(1, w // 4), max(1, h // 4)), Image.BILINEAR)
    # median first: bright dust specks would otherwise win the max filter
    bg = small.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.MaxFilter(max(3, (win // 4) | 1)))
    bg = bg.filter(ImageFilter.GaussianBlur(1.0))
    bg = np.asarray(bg.resize((w, h), Image.BILINEAR), dtype=np.float32)
    a = np.asarray(g, dtype=np.float32)
    out = np.clip(a / np.maximum(bg, 1.0) * 255.0, 0, 255)
    return Image.fromarray(out.astype(np.uint8))


def clean(img: Image.Image) -> Image.Image:
    """Grayscale page with background flattened, contrast stretched and specks removed."""
    g = _flatten(_gray(img))
    g = ImageOps.autocontrast(g, cutoff=(1, 0))  # faded ink -> black; paper stays white
    return despeckle(g)


def despeckle(g: Image.Image, ink: int = 128) -> Image.Image:
    """Remove isolated dots (dust, toner specks, paper fibres) without touching text: only a
    pixel whose 8 neighbours all disagree with it is changed. A median filter would also
    erase the 1-pixel strokes of small print."""
    a = np.asarray(g, dtype=np.uint8)
    p = np.pad(a, 1, mode="edge")
    h, w = a.shape
    nb = np.stack([p[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3) if (dy, dx) != (1, 1)])
    out = a.copy()
    lo, hi = nb.min(axis=0), nb.max(axis=0)
    dark_dot = (a < ink) & (lo >= ink)  # a black dot on paper
    light_dot = (a >= ink) & (hi < ink)  # a pinhole in a stroke
    out[dark_dot] = lo[dark_dot]
    out[light_dot] = hi[light_dot]
    return Image.fromarray(out)


def binarize(img: Image.Image, window: int = 31, offset: float = 12.0) -> Image.Image:
    """Local-mean threshold (Sauvola-like): copes with fading that varies across the page."""
    g = clean(img)
    a = np.asarray(g, dtype=np.float32)
    mean = np.asarray(g.filter(ImageFilter.BoxBlur(window // 2)), dtype=np.float32)
    return Image.fromarray(np.where(a < mean - offset, 0, WHITE).astype(np.uint8))


def variants(img: Image.Image):
    """Cleaned versions to retry reading on, best first. Same size as the input, so word
    boxes found on any of them line up with the original page."""
    c = clean(img)
    yield "cleaned", c
    yield "binarized", binarize(img)
    if max(img.size) < 2200:  # small or blurry print reads better at 2x for Tesseract
        yield "cleaned-2x", c.resize((c.width * 2, c.height * 2), Image.LANCZOS)
