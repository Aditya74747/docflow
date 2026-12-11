"""Learning loop: human-verified documents -> fine-tuning dataset.

Every reviewed document is a (page images, correct JSON) pair. `docflow-train export`
writes them in the chat format accepted by LLaMA-Factory / TRL / Unsloth / ms-swift for
Qwen2.5-VL / Qwen3-VL. scripts/finetune_qwen_vl.py trains a LoRA on it; the eval gate in
eval/run_eval.py decides whether the new model replaces tier 0.

Weighting matters: documents the model got wrong are the valuable ones, so corrected
documents are always included; clean auto-approvals are optional (pseudo-labels).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path

from . import db
from .config import get_settings
from .providers import EXTRACT_SYSTEM


def build_records(s, include_auto: bool = False, image_root: Path | None = None) -> list[dict]:
    statuses = ["approved"] + (["auto_approved"] if include_auto else [])
    pages_dir = get_settings().data_dir / "pages"
    out = []
    for d in s.query(db.Document).filter(db.Document.status.in_(statuses), db.Document.final.isnot(None)):
        imgs = [str((image_root or pages_dir) / p) for p in d.page_images]
        out.append({
            "id": d.id,
            "doc_type": d.doc_type,
            "corrected": bool(d.corrections),
            "images": imgs,
            "messages": [
                {"role": "system", "content": EXTRACT_SYSTEM.format(doc_type=d.doc_type)},
                {"role": "user", "content": "<image>" * len(imgs) + f"Extract the {d.doc_type.replace('_', ' ')} fields."},
                {"role": "assistant", "content": json.dumps(d.final, ensure_ascii=False)},
            ],
        })
    return out


def main():
    ap = argparse.ArgumentParser(description="Export reviewed documents as a fine-tuning dataset")
    ap.add_argument("out", type=Path)
    ap.add_argument("--include-auto", action="store_true", help="add auto-approved docs as pseudo-labels")
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--oversample-corrected", type=int, default=2, help="repeat corrected docs N times in train")
    a = ap.parse_args()
    db.init_db()
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "images").mkdir(exist_ok=True)
    with db.session() as s:
        recs = build_records(s, a.include_auto, image_root=a.out / "images")
    for r in recs:
        for p in r["images"]:
            shutil.copy(get_settings().data_dir / "pages" / Path(p).name, p)
    train, val = [], []
    for r in recs:
        # split by document hash so a doc never lands in both sets
        bucket = int(hashlib.md5(str(r["id"]).encode()).hexdigest(), 16) % 1000 / 1000
        (val if bucket < a.val_frac else train).append(r)
    train = [r for r in train for _ in range(a.oversample_corrected if r["corrected"] else 1)]
    random.Random(0).shuffle(train)
    for name, rows in (("train.jsonl", train), ("val.jsonl", val)):
        with open(a.out / name, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps({"records": len(recs), "train": len(train), "val": len(val),
                      "corrected": sum(r["corrected"] for r in recs)}, indent=2))
