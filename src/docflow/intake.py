"""Normalise PDFs, scans and phone photos into a small set of page images.

Downscaling here is the single largest cost lever: VLM image tokens scale with pixels.
A 12MP phone photo is ~4x the tokens of the same page at 1600px with no accuracy gain.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import mimetypes
import threading
from pathlib import Path

from PIL import Image, ImageFile, ImageOps

from .config import get_settings

log = logging.getLogger("docflow.intake")

# pdfium is not thread-safe, and the in-process queue runs documents on worker threads.
# Every pdfium call in the process goes through this lock (concurrent use crashes natively).
PDFIUM_LOCK = threading.RLock()

SUPPORTED = {".xml", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".heic"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def guess_mime(filename: str, data: bytes) -> str:
    if data[:4] == b"%PDF":
        return "application/pdf"
    from .einvoice import is_einvoice_xml

    if is_einvoice_xml(data):
        return "application/xml"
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


_TRUNCATED_LOCK = threading.Lock()


def _open_image(data: bytes) -> Image.Image:
    """Open an image, salvaging truncated files (an interrupted upload, a damaged card):
    the part that arrived is kept and the missing rest is filled in grey."""
    img = Image.open(io.BytesIO(data))
    try:
        img.load()
        return img
    except OSError as e:
        log.warning("image is truncated or damaged (%s); loading what is readable", e)
    with _TRUNCATED_LOCK:
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        try:
            img = Image.open(io.BytesIO(data))
            img.load()
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = False
    return img


def _straighten(img: Image.Image) -> Image.Image:
    if not get_settings().deskew:
        return img
    from .enhance import deskew

    out, angle = deskew(img)
    if angle:
        log.info("straightened page by %.1f degrees", angle)
    return out


def to_pages(data: bytes, mime: str) -> list[Image.Image]:
    """Page images for a document. Damage is tolerated where possible: a PDF page that will
    not render is skipped (the rest still go through), truncated images are salvaged, and
    tilted scans/photos are straightened. Only a file with no readable page is refused."""
    s = get_settings()
    pages: list[Image.Image] = []
    if mime == "application/xml":  # e-invoice: render a readable page from the XML
        from .einvoice import read, render_pdf

        fmt, fields = read(data)
        return to_pages(render_pdf(fmt, fields), "application/pdf")
    if mime == "application/pdf":
        import pypdfium2 as pdfium

        scanned: list[bool] = []
        with PDFIUM_LOCK:
            try:
                pdf = pdfium.PdfDocument(data)
            except Exception as e:  # noqa: BLE001  (pdfium raises its own error types)
                raise ValueError(f"PDF is damaged beyond repair: {e}") from e
            try:
                for i in range(min(len(pdf), s.max_pages)):
                    try:
                        page = pdf[i]
                        w, h = page.get_size()
                        scale = s.max_image_side / max(w, h)
                        pages.append(page.render(scale=scale).to_pil())
                        tp = page.get_textpage()
                        scanned.append(tp.count_chars() < 20)  # no text layer: a scan, may be tilted
                        tp.close()
                    except Exception as e:  # noqa: BLE001
                        log.warning("PDF page %d is damaged and was skipped: %s", i + 1, e)
            finally:
                pdf.close()
        # born-digital pages are never straightened: their text-layer boxes must line up
        pages = [_straighten(p) if sc else p for p, sc in zip(pages, scanned)]
        pages = [_fit(p, s.max_image_side) for p in pages]
    else:
        if mime == "image/heic":
            try:
                from pillow_heif import register_heif_opener

                register_heif_opener()
            except ImportError as e:  # pragma: no cover
                raise ValueError("HEIC needs `uv add pillow-heif`") from e
        img = _open_image(data)
        n = getattr(img, "n_frames", 1)
        for i in range(min(n, s.max_pages)):  # multi-page TIFF
            try:
                img.seek(i)
                # fit first (EXIF rotation, smaller), straighten, fit again (rotation grows the canvas)
                pages.append(_fit(_straighten(_fit(img.copy(), s.max_image_side)), s.max_image_side))
            except (OSError, EOFError) as e:
                log.warning("image frame %d is damaged and was skipped: %s", i + 1, e)
    if not pages:
        raise ValueError("document has no readable pages")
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
