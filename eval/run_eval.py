"""Evaluate extraction systems end to end: same routing rules as production.

Systems
  baseline : Tesseract + regex (docflow.baseline)
  vlm      : the configured model cascade (DOCFLOW_TIERS / DOCFLOW_PROVIDER=openai settings),
             or a single model via --base-url/--model (e.g. a freshly fine-tuned candidate)

Datasets
  synthetic[:N]     generated invoices with exact ground truth (PDF + phone-photo mix)
  damaged[:N]       the same invoices as damaged paper scans (stains, folds, fading, specks,
                    torn corner, water, tilt). Compare DOCFLOW_ENHANCE_PAGES=true vs false.
  dir:PATH          your own files with <file>.json ground truth in docflow schema
  sroie:PATH        ICDAR-2019 SROIE task-3 layout (PATH/img/*.jpg + PATH/key/*.txt)
  cord[:N]          naver-clova-ix/cord-v2 test split from Hugging Face (`uv sync --group eval`)
  kaggle:PATH       Kaggle invoice images unpacked by scripts/prepare_kaggle_invoices.py
  jsonl:PATH        val.jsonl written by `docflow-train` (held-out human-corrected docs)

Metrics
  field P/R/F1 (micro, per field), document exact-match, straight-through rate,
  STP precision (auto-approved docs that were fully correct on critical fields),
  error catch rate (docs with any critical error that were routed to review),
  cost per 1,000 docs, latency p50/p95.

  uv run python eval/run_eval.py --dataset synthetic:60 --systems baseline
  uv run python eval/run_eval.py --dataset sroie:data/SROIE/test --systems baseline,vlm \
        --base-url http://localhost:11434/v1 --model qwen2.5vl:7b
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import random
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

os.environ.setdefault("DOCFLOW_DATA_DIR", "/tmp/docflow-eval")

from rapidfuzz import fuzz  # noqa: E402

from docflow.config import ModelTier, get_settings  # noqa: E402
from docflow.intake import guess_mime, to_pages  # noqa: E402
from docflow.ocr import (  # noqa: E402
    date_candidates,
    norm_text,
    ocr_available,
    ocr_words_robust,
    parse_amount,
    words_to_text,
)
from docflow.pipeline import field_kind, route, score_fields  # noqa: E402
from docflow.providers import OCRProvider, OpenAIProvider  # noqa: E402
from docflow.schemas import CRITICAL, REGISTRY  # noqa: E402
from docflow.validation import errors, validate  # noqa: E402


# ------------------------------------------------------------------ datasets
def ds_synthetic(n, photos=0.5, seed=7, damaged=0.0):
    from docflow.synth import generate, vendor_master

    Lookup.master = vendor_master()

    out = Path(get_settings().data_dir) / (f"synth_{n}_{seed}" + ("_damaged" if damaged else ""))
    man = generate(out, n, photos, seed=seed, po_numbers=None, damaged_frac=damaged)
    for m in man:
        yield m["file"], (out / m["file"]).read_bytes(), "invoice", m["gt"], m["kind"]


def ds_dir(path):
    for f in sorted(Path(path).iterdir()):
        if f.suffix == ".json" or not f.is_file():
            continue
        gt_path = f.with_name(f.name + ".json")
        if gt_path.exists():
            gt = json.loads(gt_path.read_text(encoding="utf-8"))
            yield f.name, f.read_bytes(), gt.pop("_doc_type", "invoice"), gt, "photo" if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic") else "pdf"


def _iso(s):
    c = sorted(date_candidates(s))
    if not c:
        return None
    from dateutil import parser as dp

    try:
        return dp.parse(s, dayfirst=True).date().isoformat()
    except (ValueError, OverflowError):
        return c[0]


def ds_sroie(path):
    p = Path(path)
    for img in sorted((p / "img").glob("*.jpg")):
        key = p / "key" / (img.stem + ".txt")
        if not key.exists():
            continue
        k = json.loads(key.read_text(encoding="utf-8", errors="ignore"))
        gt = {"vendor_name": k.get("company"), "vendor_address": k.get("address"),
              "date": _iso(k.get("date", "")), "total": parse_amount(k.get("total"))}
        yield img.name, img.read_bytes(), "receipt", gt, "scan"


def ds_cord(n=None):
    from datasets import load_dataset  # uv sync --group eval

    ds = load_dataset("naver-clova-ix/cord-v2", split="test")
    for i, row in enumerate(ds):
        if n and i >= n:
            break
        g = json.loads(row["ground_truth"])["gt_parse"]
        menu = g.get("menu", [])
        menu = menu if isinstance(menu, list) else [menu]
        tot = g.get("total", {}) or {}
        sub = g.get("sub_total", {}) or {}
        gt = {
            "total": parse_amount(tot.get("total_price")) if isinstance(tot, dict) else None,
            "subtotal": parse_amount(sub.get("subtotal_price")) if isinstance(sub, dict) else None,
            "tax_amount": parse_amount(sub.get("tax_price")) if isinstance(sub, dict) else None,
            "line_items": [{"description": m.get("nm") if isinstance(m.get("nm"), str) else None,
                            "quantity": parse_amount(m.get("cnt")) if isinstance(m.get("cnt"), str) else None,
                            "amount": parse_amount(m.get("price")) if isinstance(m.get("price"), str) else None} for m in menu],
        }
        buf = io.BytesIO()
        row["image"].convert("RGB").save(buf, "JPEG", quality=90)
        yield f"cord_{i}.jpg", buf.getvalue(), "receipt", {k: v for k, v in gt.items() if v not in (None, [])}, "photo"


def ds_kaggle(path):
    p = Path(path)
    seen = set()
    for labels in sorted((p / "labels").glob("*.csv")):
        with labels.open(encoding="utf8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        for row in rows:
            name = row["File Name"]
            img = p / "images" / name
            if name in seen or not img.exists():
                continue
            seen.add(name)
            j = json.loads(row["Json Data"])
            inv, totals = j["invoice"], j["subtotal"]
            one_line = lambda s: " ".join(s.split())  # noqa: E731
            gt = {
                "vendor_name": one_line(inv["seller_name"]),
                "vendor_address": one_line(inv["seller_address"]),
                "customer_name": one_line(inv["client_name"]),
                "invoice_number": inv["invoice_number"],
                "invoice_date": dt.datetime.strptime(inv["invoice_date"], "%m/%d/%Y").date().isoformat(),
                # a few labels hold the tax rate ("10%") instead of the amount
                "tax_amount": None if "%" in totals["tax"] else parse_amount(totals["tax"]),
                "total": parse_amount(totals["total"]),
                "line_items": [{"description": one_line(it["description"]), "quantity": parse_amount(it["quantity"]),
                                "amount": parse_amount(it["total_price"])} for it in j["items"]],
            }
            yield name, img.read_bytes(), "invoice", {k: v for k, v in gt.items() if v not in (None, "", [])}, "scan"


def ds_jsonl(path):
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        img = Path(r["images"][0])
        yield img.name, img.read_bytes(), r["doc_type"], json.loads(r["messages"][-1]["content"]), "reviewed"


def load_dataset_spec(spec):
    kind, _, arg = spec.partition(":")
    if kind == "synthetic":
        return ds_synthetic(int(arg or 40))
    if kind == "damaged":
        return ds_synthetic(int(arg or 40), photos=0.0, damaged=1.0)
    if kind == "dir":
        return ds_dir(arg)
    if kind == "sroie":
        return ds_sroie(arg)
    if kind == "cord":
        return ds_cord(int(arg) if arg else None)
    if kind == "kaggle":
        return ds_kaggle(arg)
    if kind == "jsonl":
        return ds_jsonl(arg)
    raise SystemExit(f"unknown dataset {spec}")


# ------------------------------------------------------------------ matching
def match(field, pred, gt, text_thr=90):
    if gt is None:
        return pred is None
    if pred is None:
        return False
    k = field_kind(field)
    if k == "amount":
        try:
            return abs(float(pred) - float(gt)) <= 0.011
        except (TypeError, ValueError):
            return False
    if k == "date":
        return str(pred) == str(gt)
    if k in ("id", "currency"):
        return re.sub(r"[^0-9A-Z]", "", str(pred).upper()) == re.sub(r"[^0-9A-Z]", "", str(gt).upper())
    return fuzz.ratio(norm_text(pred), norm_text(gt)) >= text_thr


def line_amount_counts(pred_lines, gt_lines):
    """Multiset match of line amounts (order-insensitive)."""
    gt_a = [round(x["amount"], 2) for x in gt_lines if x.get("amount") is not None]
    pr_a = [round(x["amount"], 2) for x in (pred_lines or []) if x.get("amount") is not None]
    tp = 0
    pool = list(gt_a)
    for a in pr_a:
        if a in pool:
            pool.remove(a)
            tp += 1
    return tp, len(pr_a) - tp, len(gt_a) - tp


# ------------------------------------------------------------------ systems
class Lookup:  # eval has no ERP: PO checks pass; vendor master only where the dataset has one
    master = None

    def get_po(self, n):
        return {"po_number": n, "vendor_name": "", "amount_total": 1e12, "status": "open"}

    def find_duplicate(self, v, n):
        return None

    def vendors(self):
        return self.master


def run_system(provider, doc_type, pages, words, text):
    tiers = provider.tiers()
    best, cost, tin, tout, tried = None, 0.0, 0, 0, 0
    t0 = time.perf_counter()
    for tier in tiers:
        tried += 1
        res = provider.extract(tier, doc_type, pages, text)
        cost += res.cost_usd
        tin += res.tokens_in
        tout += res.tokens_out
        checks = validate(doc_type, res.data, Lookup(), page_text=text)
        conf, _ = score_fields(res.data, res.field_conf, provider.prior_confidence(), words, checks, text)
        status, reasons = route(doc_type, 1.0, checks, conf)
        cand = (len(errors(checks)), len(reasons), res.data, status, reasons)
        if best is None or cand[:2] < best[:2]:
            best = cand
        if status == "auto_approved":
            break
    return {"data": best[2], "status": best[3], "reasons": best[4], "cost": cost, "tokens_in": tin,
            "tokens_out": tout, "tiers": tried, "latency_ms": (time.perf_counter() - t0) * 1000}


def make_systems(names, args):
    out = {}
    for n in names:
        if n == "baseline":
            out[n] = OCRProvider()
        elif n == "vlm":
            p = OpenAIProvider()
            if args.model:
                tier = ModelTier(name="eval", base_url=args.base_url, model=args.model, api_key=args.api_key or os.getenv("OPENAI_API_KEY", "x"),
                                 price_in=args.price_in, price_out=args.price_out, gpu_cost_per_hour=args.gpu_cost_per_hour,
                                 structured=args.structured, logprobs=args.logprobs)
                p.tiers = lambda t=tier: [t]
            out[n] = p
    return out


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default="synthetic:40")
    ap.add_argument("--systems", default="baseline")
    ap.add_argument("--base-url", default="http://localhost:11434/v1")
    ap.add_argument("--model")
    ap.add_argument("--api-key")
    ap.add_argument("--price-in", type=float, default=0.0, help="USD per 1M input tokens")
    ap.add_argument("--price-out", type=float, default=0.0)
    ap.add_argument("--gpu-cost-per-hour", type=float, default=0.0, help="self-hosted: amortised $/h")
    ap.add_argument("--structured", default="json_schema", choices=["json_schema", "json_object"])
    ap.add_argument("--logprobs", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", type=Path, default=Path("eval/results"))
    ap.add_argument("--show-failures", type=int, default=5)
    args = ap.parse_args()

    if not ocr_available():
        if "baseline" in args.systems.split(","):
            sys.exit("error: the baseline system needs Tesseract, which was not found. Install it, open a new "
                     "terminal (or set DOCFLOW_TESSERACT_CMD to tesseract.exe) and run again.")
        print("warning: tesseract not found; grounding/highlighting disabled", file=sys.stderr)
    systems = make_systems(args.systems.split(","), args)
    docs = list(load_dataset_spec(args.dataset))
    if args.limit:
        random.Random(0).shuffle(docs)
        docs = docs[: args.limit]
    print(f"{len(docs)} documents from {args.dataset}; systems: {', '.join(systems)}")

    results = {name: [] for name in systems}
    for i, (fn, data, doc_type, gt, kind) in enumerate(docs):
        t0 = time.perf_counter()
        pages = to_pages(data, guess_mime(fn, data))
        words = [ocr_words_robust(p, get_settings().enhance_pages)[0] for p in pages]
        text = "\n\n".join(words_to_text(w) for w in words)
        ocr_ms = (time.perf_counter() - t0) * 1000
        for name, prov in systems.items():
            try:
                r = run_system(prov, doc_type, pages, words, text)
            except Exception as e:  # noqa: BLE001
                r = {"data": {}, "status": "failed", "reasons": [str(e)[:200]], "cost": 0, "tokens_in": 0, "tokens_out": 0, "tiers": 0, "latency_ms": 0}
            r["latency_ms"] += ocr_ms
            r.update(file=fn, kind=kind, doc_type=doc_type, gt=gt)
            results[name].append(r)
        if (i + 1) % 10 == 0 or i + 1 == len(docs):
            print(f"  {i + 1}/{len(docs)}", file=sys.stderr, flush=True)
    print(file=sys.stderr)

    args.out.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, rs in results.items():
        report[name] = summarise(rs)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (args.out / f"{stamp}.json").write_text(json.dumps({"dataset": args.dataset, "n": len(docs), "report": report,
                                                        "docs": {k: v for k, v in results.items()}}, indent=1, default=str))
    md = to_markdown(args.dataset, len(docs), report)
    (args.out / f"{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    for name, rs in results.items():
        show_failures(name, rs, args.show_failures)


def summarise(rs):
    per = defaultdict(lambda: [0, 0, 0])  # tp fp fn
    exact = 0
    stp = stp_ok = err_docs = caught = 0
    for r in rs:
        gt, pred, dt = r["gt"], r["data"] or {}, r["doc_type"]
        fields = [f for f in REGISTRY[dt].model_fields if f != "line_items" and f in gt]
        all_ok = True
        crit_ok = True
        for f in fields:
            g, p = gt.get(f), pred.get(f)
            ok = match(f, p, g)
            if g is not None and p is not None and ok:
                per[f][0] += 1
            else:
                if p is not None:
                    per[f][1] += 1
                if g is not None:
                    per[f][2] += 1
            if not ok and (g is not None or p is not None):
                all_ok = False
                if f in CRITICAL.get(dt, []) or f in ("vendor_iban", "po_number"):
                    crit_ok = False
        if gt.get("line_items"):
            tp, fp, fn = line_amount_counts(pred.get("line_items"), gt["line_items"])
            per["line_items[].amount"][0] += tp
            per["line_items[].amount"][1] += fp
            per["line_items[].amount"][2] += fn
            if fp or fn:
                all_ok = False
        r["correct"], r["critical_correct"] = all_ok, crit_ok
        exact += all_ok
        if r["status"] == "auto_approved":
            stp += 1
            stp_ok += crit_ok
        if not crit_ok:
            err_docs += 1
            caught += r["status"] != "auto_approved"
    tp = sum(v[0] for v in per.values())
    fp = sum(v[1] for v in per.values())
    fn = sum(v[2] for v in per.values())
    f1 = lambda t, p_, n_: (2 * t / (2 * t + p_ + n_)) if (2 * t + p_ + n_) else None  # noqa: E731
    lat = [r["latency_ms"] for r in rs]
    n = len(rs)
    return {
        "n": n,
        "micro_precision": tp / (tp + fp) if tp + fp else None,
        "micro_recall": tp / (tp + fn) if tp + fn else None,
        "micro_f1": f1(tp, fp, fn),
        "per_field_f1": {k: round(f1(*v), 4) for k, v in sorted(per.items()) if f1(*v) is not None},
        "doc_exact_match": exact / n if n else None,
        "critical_exact": sum(r["critical_correct"] for r in rs) / n if n else None,
        "stp_rate": stp / n if n else None,
        "stp_precision": stp_ok / stp if stp else None,
        "error_catch_rate": caught / err_docs if err_docs else None,
        "docs_with_critical_error": err_docs,
        "cost_per_1000": 1000 * sum(r["cost"] for r in rs) / n if n else 0,
        "tokens_per_doc": statistics.mean([r["tokens_in"] + r["tokens_out"] for r in rs]) if rs else 0,
        "escalation_rate": sum(r["tiers"] > 1 for r in rs) / n if n else 0,
        "latency_p50_ms": statistics.median(lat) if lat else None,
        "latency_p95_ms": sorted(lat)[int(0.95 * (len(lat) - 1))] if lat else None,
        "by_kind": {k: sum(r["correct"] for r in rs if r["kind"] == k) / max(1, sum(r["kind"] == k for r in rs))
                    for k in sorted({r["kind"] for r in rs})},
        "failed": sum(r["status"] == "failed" for r in rs),
    }


def _p(v):
    return "—" if v is None else f"{100 * v:.1f}%"


def to_markdown(ds, n, rep):
    names = list(rep)
    rows = [
        ("Field micro-F1", lambda r: _p(r["micro_f1"])),
        ("Field precision / recall", lambda r: f'{_p(r["micro_precision"])} / {_p(r["micro_recall"])}'),
        ("Critical fields all correct (per doc)", lambda r: _p(r["critical_exact"])),
        ("All fields exact (per doc)", lambda r: _p(r["doc_exact_match"])),
        ("Straight-through rate", lambda r: _p(r["stp_rate"])),
        ("STP precision (auto-approved & correct)", lambda r: _p(r["stp_precision"])),
        ("Error catch rate (bad docs sent to review)", lambda r: _p(r["error_catch_rate"]) + f' of {r["docs_with_critical_error"]}'),
        ("Cost per 1,000 docs", lambda r: f'${r["cost_per_1000"]:.2f}'),
        ("Tokens per doc", lambda r: f'{r["tokens_per_doc"]:.0f}'),
        ("Escalated to next tier", lambda r: _p(r["escalation_rate"])),
        ("Latency p50 / p95", lambda r: f'{r["latency_p50_ms"] / 1000:.1f}s / {r["latency_p95_ms"] / 1000:.1f}s'),
    ]
    out = [f"## Eval: `{ds}` — {n} documents\n", "| Metric | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for label, fn in rows:
        out.append(f"| {label} | " + " | ".join(fn(rep[x]) for x in names) + " |")
    fields = sorted({f for x in names for f in rep[x]["per_field_f1"]})
    out += ["", "### Per-field F1", "| Field | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for f in fields:
        out.append(f"| `{f}` | " + " | ".join(_p(rep[x]["per_field_f1"].get(f)) for x in names) + " |")
    kinds = sorted({k for x in names for k in rep[x]["by_kind"]})
    out += ["", "### Exact match by input kind", "| Kind | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for k in kinds:
        out.append(f"| {k} | " + " | ".join(_p(rep[x]["by_kind"].get(k)) for x in names) + " |")
    return "\n".join(out) + "\n"


def show_failures(name, rs, k):
    """Print documents that were wrong, and whether routing caught them."""
    bad = [r for r in rs if not r["critical_correct"]]
    if not bad or not k:
        return
    print(f"\n--- {name}: {len(bad)} docs with critical-field errors (showing {min(k, len(bad))}) ---")
    for r in bad[:k]:
        diffs = [f"{f}: got {r['data'].get(f)!r}, truth {r['gt'].get(f)!r}" for f in r["gt"]
                 if f != "line_items" and not match(f, (r["data"] or {}).get(f), r["gt"].get(f))]
        print(f"{r['file']} [{r['kind']}] -> {r['status']}")
        for d in diffs[:4]:
            print("    " + d)
        if r["status"] != "auto_approved":
            print("    caught by: " + "; ".join(r["reasons"][:3]))


if __name__ == "__main__":
    main()
