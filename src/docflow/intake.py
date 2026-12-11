"""Normalise PDFs, scans and phone photos into a small set of page images.

Downscaling here is the single largest cost lever: VLM image tokens scale with pixels.
A 12MP phone photo is ~4x the tokens of the same page at 1600px with no accuracy gain.
"""
from __future__ import annotations

import base64
import hashlib
import io
import mimetypes
import threading
from pathlib import Path

from PIL import Image, ImageOps

from .config import get_settings

# pdfium is not thread-safe, and the in-process queue runs documents on worker threads.
# Every pdfium call in the process goes through this lock (concurrent use crashes natively).
PDFIUM_LOCK = threading.RLock()

SUPPORTED = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".heic"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guess_mime(filename: str, data: bytes) -> str:
    if data[:4] == b"%PDF":
        return "application/pdf"
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def _fit(img: Image.Image, max_side: int) -> Image.Image:
    img = ImageOps.exif_transpose(img)  # phone photos are often stored sideways
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    return img.convert("RGB")


def to_pages(data: bytes, mime: str) -> list[Image.Image]:
    s = get_settings()
    pages: list[Image.Image] = []
    if mime == "application/pdf":
        import pypdfium2 as pdfium

        with PDFIUM_LOCK:
            pdf = pdfium.PdfDocument(data)
            try:
                for i in range(min(len(pdf), s.max_pages)):
                    page = pdf[i]
                    w, h = page.get_size()
                    scale = s.max_image_side / max(w, h)
                    pages.append(page.render(scale=scale).to_pil())
            finally:
                pdf.close()
        pages = [_fit(p, s.max_image_side) for p in pages]
    else:
        if mime == "image/heic":
            try:
                from pillow_heif import register_heif_opener

                register_heif_opener()
            except ImportError as e:  # pragma: no cover
                raise ValueError("HEIC needs `uv add pillow-heif`") from e
        img = Image.open(io.BytesIO(data))
        n = getattr(img, "n_frames", 1)
        for i in range(min(n, s.max_pages)):  # multi-page TIFF
            img.seek(i)
            pages.append(_fit(img.copy(), s.max_image_side))
    if not pages:
        raise ValueError("document has no pages")
    return pages


def image_data_url(img: Image.Image, quality: int | None = None) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality or get_settings().jpeg_quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def store_original(doc_id: int, filename: str, data: bytes) -> Path:
    d = get_settings().data_dir / "files"
    p = d / f"{doc_id}_{Path(filename).name}"
    p.write_bytes(data)
    return p


def store_pages(doc_id: int, pages: list[Image.Image]) -> tuple[list[str], list[list[int]]]:
    d = get_settings().data_dir / "pages"
    paths, sizes = [], []
    for i, img in enumerate(pages):
        p = d / f"{doc_id}_p{i}.png"
        img.save(p, optimize=True)
        paths.append(p.name)
        sizes.append(list(img.size))
    return paths, sizes


def load_pages(names: list[str]) -> list[Image.Image]:
    d = get_settings().data_dir / "pages"
    return [Image.open(d / n).convert("RGB") for n in names]
