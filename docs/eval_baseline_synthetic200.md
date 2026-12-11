## Eval: `synthetic:200` — 200 documents

| Metric | baseline |
|---|---|
| Field micro-F1 | 78.5% |
| Field precision / recall | 95.2% / 66.8% |
| Critical fields all correct (per doc) | 59.0% |
| All fields exact (per doc) | 0.0% |
| Straight-through rate | 31.5% |
| STP precision (auto-approved & correct) | 100.0% |
| Error catch rate (bad docs sent to review) | 100.0% of 82 |
| Cost per 1,000 docs | $0.00 |
| Tokens per doc | 0 |
| Escalated to next tier | 0.0% |
| Latency p50 / p95 | 0.7s / 1.0s |

### Per-field F1
| Field | baseline |
|---|---|
| `currency` | 95.3% |
| `customer_name` | 0.0% |
| `due_date` | 95.6% |
| `invoice_date` | 97.7% |
| `invoice_number` | 97.7% |
| `line_items[].amount` | 73.7% |
| `subtotal` | 82.3% |
| `tax_amount` | 60.0% |
| `total` | 89.6% |
| `vendor_address` | 0.0% |
| `vendor_iban` | 78.9% |
| `vendor_name` | 88.0% |
| `vendor_vat_id` | 93.2% |

### Exact match by input kind
| Kind | baseline |
|---|---|
| pdf | 0.0% |
| photo | 0.0% |
