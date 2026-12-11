"""Unpack Kaggle's osamahosamabdellatif/high-quality-invoice-images-for-ocr zip for eval and `docflow process`.

The zip repeats batches 1 and 2 inside batch_3, so images are flattened and de-duplicated by name:

  <out>/images/   every unique invoice image
  <out>/labels/   the ground-truth CSVs (they only cover batch 1)
  <out>/sample/   copies of the first --sample labelled images, for quick runs

  uv run python scripts/prepare_kaggle_invoices.py "$HOME/Downloads/archive (2).zip"
"""
from __future__ import annotations

import argparse
import csv
import shutil
import zipfile
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip", type=Path)
    ap.add_argument("--out", type=Path, default=Path("data/datasets/kaggle_invoices_ocr"))
    ap.add_argument("--sample", type=int, default=20)
    a = ap.parse_args()

    images, labels, sample = a.out / "images", a.out / "labels", a.out / "sample"
    for d in (images, labels, sample):
        d.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(a.zip) as z:
        for info in z.infolist():
            name = Path(info.filename).name
            dest = {".jpg": images, ".csv": labels}.get(Path(name).suffix.lower())
            if dest is None:
                continue
            target = dest / name
            if not target.exists() or target.stat().st_size != info.file_size:  # safe to re-run after an interruption
                target.write_bytes(z.read(info))

    labelled = set()
    for f in labels.glob("*.csv"):
        with f.open(encoding="utf8", newline="") as fh:
            labelled |= {row["File Name"] for row in csv.DictReader(fh)}
    for name in sorted(labelled)[: a.sample]:
        shutil.copy2(images / name, sample / name)

    print(f"{sum(1 for _ in images.iterdir())} images, {len(labelled)} labelled, {a.sample} in sample -> {a.out}")


if __name__ == "__main__":
    main()
