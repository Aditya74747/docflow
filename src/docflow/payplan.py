"""Cash-aware payment plan.

Validation answers "may we pay this invoice?". The payment plan answers the next question
an AP clerk has every morning: "with the cash I have, and when more arrives, what can I
pay on time, and what will slip?"

For each currency separately:
  1. Start from approved, unpaid invoices with a positive total. Invoices without a due
     date cannot be planned and are listed with the reason.
  2. Cash is a dated series: the opening balance plus confirmed inflows on their dates,
     minus the payments already planned.
  3. Invoices are taken in order: prioritised suppliers first, then earliest due date (overdue
     first), then document id as a stable tie-break. Each is paid on its due date (or today,
     if overdue) when cash on that day *and every later day* still covers it. Otherwise
     it moves to the earliest later day that is funded (late), or stays unfunded.
     Paying on the due date, not earlier, keeps cash available for longest.
  4. Independently of the schedule, the gap on each day is
     (everything due by that day) - (all cash available by that day). Its maximum is the
     extra cash that would let every invoice be paid on time.

Pure functions, no database: the API collects the invoices and calls `plan()`.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class Bill:
    id: int
    vendor: str | None
    number: str | None
    currency: str
    amount: float
    due: dt.date | None
    priority: bool = False


@dataclass
class Cash:
    opening: float = 0.0
    inflows: list[tuple[dt.date, float]] = field(default_factory=list)


def _days(start: dt.date, n: int) -> list[dt.date]:
    return [start + dt.timedelta(days=i) for i in range(n)]


def plan_currency(bills: list[Bill], cash: Cash, start: dt.date, horizon: int) -> dict:
    days = _days(start, horizon)
    last = days[-1]
    inflow_on = defaultdict(float)
    for d, a in cash.inflows:
        if start <= d <= last:
            inflow_on[d] += a
        elif d < start:  # money that already arrived is part of today's balance
            inflow_on[start] += a
    # available[i] = cash on day i before any planned payment
    available, run = [], cash.opening
    for d in days:
        run += inflow_on[d]
        available.append(run)
    spent = [0.0] * horizon  # cumulative planned payments up to and including day i

    def headroom(i: int) -> float:
        return min(available[j] - spent[j] for j in range(i, horizon))

    rows = []
    order = sorted(bills, key=lambda b: (not b.priority, b.due or dt.date.max, b.id))
    for b in order:
        target = max(b.due, start) if b.due else start
        row = {"id": b.id, "vendor": b.vendor, "number": b.number, "amount": round(b.amount, 2),
               "due": b.due.isoformat() if b.due else None, "priority": b.priority,
               "overdue_days": (start - b.due).days if b.due and b.due < start else 0}
        if target > last:
            rows.append({**row, "pay_on": None, "status": "later", "days_late": 0,
                         "note": "due after the planning window"})
            continue
        ti = (target - start).days
        pay_i = next((i for i in range(ti, horizon) if headroom(i) >= b.amount - 1e-9), None)
        if pay_i is None:
            rows.append({**row, "pay_on": None, "status": "unfunded", "days_late": None,
                         "note": "not enough cash in the planning window"})
            continue
        for j in range(pay_i, horizon):
            spent[j] += b.amount
        late = max(0, pay_i - ti)
        pay_on = days[pay_i]
        status = "late" if late else ("pay_today" if pay_i == 0 else "scheduled")
        note = f"{late} day(s) after due date" if late else ("overdue: pay now" if row["overdue_days"] else "")
        rows.append({**row, "pay_on": pay_on.isoformat(), "status": status, "days_late": late, "note": note})

    # Gap analysis, independent of the scheduling order.
    daily, worst, first_short = [], 0.0, None
    for i, d in enumerate(days):
        due_cum = sum(b.amount for b in bills if (b.due or start) <= d)
        short = max(0.0, due_cum - available[i])
        if short > 0.005 and first_short is None:
            due_today = [b.id for b in bills if b.due and max(b.due, start) == d] or None
            first_short = {"date": d.isoformat(), "amount": round(short, 2), "invoices_due": due_today}
        worst = max(worst, short)
        paid_today = sum(r["amount"] for r in rows if r["pay_on"] == d.isoformat())
        daily.append({"date": d.isoformat(), "inflow": round(inflow_on[d] + (cash.opening if i == 0 else 0), 2),
                      "payments": round(paid_today, 2), "balance": round(available[i] - spent[i], 2),
                      "due_cumulative": round(due_cum, 2), "shortfall": round(short, 2)})

    in_window = [r for r in rows if r["status"] != "later"]
    return {
        "opening": round(cash.opening, 2),
        "inflows": [{"date": d.isoformat(), "amount": a} for d, a in sorted(cash.inflows)],
        "rows": rows,
        "daily": daily,
        "first_shortfall": first_short,
        "extra_cash_needed": round(worst, 2),
        "summary": {
            "invoices": len(in_window),
            "on_time": sum(r["status"] in ("pay_today", "scheduled") for r in in_window),
            "late": sum(r["status"] == "late" for r in in_window),
            "unfunded": sum(r["status"] == "unfunded" for r in in_window),
            "later": len(rows) - len(in_window),
            "due_in_window": round(sum(r["amount"] for r in in_window), 2),
            "pay_today": round(sum(r["amount"] for r in rows if r["status"] == "pay_today"), 2),
        },
    }


def plan(bills: list[Bill], cash: dict[str, Cash], start: dt.date, horizon: int = 14) -> dict:
    horizon = max(1, min(horizon, 120))
    by_cur: dict[str, list[Bill]] = defaultdict(list)
    for b in bills:
        by_cur[b.currency].append(b)
    return {
        "start": start.isoformat(),
        "horizon_days": horizon,
        "currencies": {c: plan_currency(bs, cash.get(c, Cash()), start, horizon) for c, bs in sorted(by_cur.items())},
    }
