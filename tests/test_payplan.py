import datetime as dt

from docflow.payplan import Bill, Cash, plan

MON = dt.date(2026, 6, 1)  # a Monday
WED, THU, FRI = MON + dt.timedelta(2), MON + dt.timedelta(3), MON + dt.timedelta(4)


def _bills():
    return [
        Bill(1, "Supplier A", "A-1", "CHF", 12000, MON),
        Bill(2, "Supplier B", "B-1", "CHF", 9000, WED),
        Bill(3, "Supplier C", "C-1", "CHF", 8000, WED),
        Bill(4, "Supplier D", "D-1", "CHF", 6000, FRI),
    ]


def test_cash_shortfall_moves_one_invoice_a_day_late():
    """25k on Monday, 10k arriving Thursday: the week is funded, Wednesday is not."""
    p = plan(_bills(), {"CHF": Cash(25000, [(THU, 10000)])}, MON, 7)["currencies"]["CHF"]
    rows = {r["id"]: r for r in p["rows"]}
    assert rows[1]["pay_on"] == MON.isoformat() and rows[1]["status"] == "pay_today"
    assert rows[2]["pay_on"] == WED.isoformat() and rows[2]["status"] == "scheduled"
    assert rows[3]["pay_on"] == THU.isoformat() and rows[3]["status"] == "late" and rows[3]["days_late"] == 1
    assert rows[4]["pay_on"] == FRI.isoformat() and rows[4]["status"] == "scheduled"
    assert p["first_shortfall"] == {"date": WED.isoformat(), "amount": 4000.0, "invoices_due": [2, 3]}
    assert p["extra_cash_needed"] == 4000.0
    assert p["summary"] == {"invoices": 4, "on_time": 3, "late": 1, "unfunded": 0, "later": 0,
                            "due_in_window": 35000.0, "pay_today": 12000.0}


def test_moving_cash_earlier_fixes_the_late_payment():
    p = plan(_bills(), {"CHF": Cash(25000, [(WED, 4000), (THU, 6000)])}, MON, 7)["currencies"]["CHF"]
    assert all(r["status"] in ("pay_today", "scheduled") for r in p["rows"])
    assert p["first_shortfall"] is None and p["extra_cash_needed"] == 0


def test_priority_supplier_is_paid_first():
    p = plan(_bills(), {"CHF": Cash(25000, [(THU, 10000)])}, MON, 7)
    prio = [Bill(b.id, b.vendor, b.number, b.currency, b.amount, b.due, priority=b.id == 3) for b in _bills()]
    rows = {r["id"]: r for r in plan(prio, {"CHF": Cash(25000, [(THU, 10000)])}, MON, 7)["currencies"]["CHF"]["rows"]}
    assert rows[3]["status"] == "scheduled" and rows[2]["status"] == "late"
    assert p["currencies"]["CHF"]["extra_cash_needed"] == 4000.0  # gap does not depend on the order


def test_unfunded_overdue_and_later_and_currencies_are_separate():
    bills = [Bill(1, "A", "1", "EUR", 500, MON - dt.timedelta(5)),  # overdue
             Bill(2, "B", "2", "EUR", 10_000, WED),                   # never fundable
             Bill(3, "C", "3", "EUR", 100, MON + dt.timedelta(60)),   # beyond the window
             Bill(4, "D", "4", "GBP", 50, MON)]
    p = plan(bills, {"EUR": Cash(1000), "GBP": Cash(0)}, MON, 14)["currencies"]
    eur = {r["id"]: r for r in p["EUR"]["rows"]}
    assert eur[1]["status"] == "pay_today" and eur[1]["overdue_days"] == 5
    assert eur[2]["status"] == "unfunded" and eur[2]["pay_on"] is None
    assert eur[3]["status"] == "later"
    assert p["GBP"]["rows"][0]["status"] == "unfunded"  # EUR cash does not pay GBP bills
