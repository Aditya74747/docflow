# Baseline evaluation (0.3.0)

Tesseract 5.4 (eng+deu) + regex baseline, Windows, `eval/run_eval.py`. Generated datasets are deterministic (seed 7).

## Eval: `synthetic:200` — 200 documents

| Metric | baseline |
|---|---|
| Field micro-F1 | 80.8% |
| Field precision / recall | 96.3% / 69.5% |
| Critical fields all correct (per doc) | 68.5% |
| All fields exact (per doc) | 0.0% |
| Straight-through rate | 37.5% |
| STP precision (auto-approved & correct) | 100.0% |
| Error catch rate (bad docs sent to review) | 100.0% of 63 |
| Cost per 1,000 docs | $0.00 |
| Tokens per doc | 0 |
| Escalated to next tier | 0.0% |
| Latency p50 / p95 | 0.7s / 1.7s |

### Per-field F1
| Field | baseline |
|---|---|
| `currency` | 97.7% |
| `customer_name` | 0.0% |
| `due_date` | 97.5% |
| `invoice_date` | 95.9% |
| `invoice_number` | 95.9% |
| `line_items[].amount` | 73.9% |
| `subtotal` | 82.6% |
| `tax_amount` | 81.3% |
| `total` | 92.2% |
| `vendor_address` | 0.0% |
| `vendor_iban` | 86.4% |
| `vendor_name` | 89.5% |
| `vendor_vat_id` | 94.6% |

### Exact match by input kind
| Kind | baseline |
|---|---|
| pdf | 0.0% |
| photo | 0.0% |

---

## Damaged documents, page cleanup on (default)

### Eval: `damaged:200` — 200 documents

| Metric | baseline |
|---|---|
| Field micro-F1 | 81.9% |
| Field precision / recall | 96.0% / 71.4% |
| Critical fields all correct (per doc) | 57.0% |
| All fields exact (per doc) | 0.0% |
| Straight-through rate | 26.5% |
| STP precision (auto-approved & correct) | 96.2% |
| Error catch rate (bad docs sent to review) | 97.7% of 86 |
| Cost per 1,000 docs | $0.00 |
| Tokens per doc | 0 |
| Escalated to next tier | 0.0% |
| Latency p50 / p95 | 1.3s / 1.9s |

### Per-field F1
| Field | baseline |
|---|---|
| `currency` | 99.2% |
| `customer_name` | 0.0% |
| `due_date` | 96.1% |
| `invoice_date` | 95.3% |
| `invoice_number` | 93.7% |
| `line_items[].amount` | 78.2% |
| `subtotal` | 89.2% |
| `tax_amount` | 89.0% |
| `total` | 90.5% |
| `vendor_address` | 0.0% |
| `vendor_iban` | 82.2% |
| `vendor_name` | 86.2% |
| `vendor_vat_id` | 95.7% |

### Exact match by input kind
| Kind | baseline |
|---|---|
| damaged | 0.0% |

---

## Damaged documents, page cleanup off (`DOCFLOW_ENHANCE_PAGES=false DOCFLOW_DESKEW=false`)

### Eval: `damaged:200` — 200 documents

| Metric | baseline |
|---|---|
| Field micro-F1 | 76.9% |
| Field precision / recall | 95.3% / 64.4% |
| Critical fields all correct (per doc) | 47.5% |
| All fields exact (per doc) | 0.0% |
| Straight-through rate | 21.5% |
| STP precision (auto-approved & correct) | 95.3% |
| Error catch rate (bad docs sent to review) | 98.1% of 105 |
| Cost per 1,000 docs | $0.00 |
| Tokens per doc | 0 |
| Escalated to next tier | 0.0% |
| Latency p50 / p95 | 0.7s / 0.8s |

### Per-field F1
| Field | baseline |
|---|---|
| `currency` | 93.9% |
| `customer_name` | 0.0% |
| `due_date` | 88.7% |
| `invoice_date` | 88.0% |
| `invoice_number` | 87.4% |
| `line_items[].amount` | 73.7% |
| `subtotal` | 86.3% |
| `tax_amount` | 83.9% |
| `total` | 87.7% |
| `vendor_address` | 0.0% |
| `vendor_iban` | 82.9% |
| `vendor_name` | 78.6% |
| `vendor_vat_id` | 87.9% |

### Exact match by input kind
| Kind | baseline |
|---|---|
| damaged | 0.0% |
