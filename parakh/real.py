"""Real statements: six months of a real bank account, anonymised.

The records come from a Czech bank, 1993 to 1998, released for the PKDD'99
Discovery Challenge. Real statements have no payslip or form beside them, so
three things are checked: the running balance, the bank's interest, and the
pattern, using a model trained on real statements (train_real.py).
"""
import calendar
import copy
import json
import math
from datetime import date
from pathlib import Path

from .rng import Rng

HERE = Path(__file__).parent.parent / "data"
TOLERANCE = 100  # the bank rounded some rows, so allow a difference of 1.00
TEXT = {
    ("PRIJEM", "VKLAD"): "Cash deposit", ("PRIJEM", "PREVOD Z UCTU"): "Transfer in", ("VYDAJ", "VYBER"): "Cash withdrawal",
    ("VYBER", "VYBER"): "Cash withdrawal", ("VYDAJ", "PREVOD NA UCET"): "Transfer out", ("VYDAJ", "VYBER KARTOU"): "Card withdrawal",
}
LABEL = {"SIPO": "household bills", "DUCHOD": "pension", "POJISTNE": "insurance", "UVER": "loan payment"}

TRICKS = [
    ("one_amount", "Change one amount", "Raises one amount and leaves the rest alone."),
    ("one_balance", "Change one balance", "Raises one balance and leaves the rest alone."),
    ("income_no_interest", "Raise income, redo balances", "Lifts every regular payment in and redoes the balances, but forgets the interest."),
    ("one_fixed", "Change one payment, fix everything", "Raises one payment in and redoes every sum, even the interest."),
    ("raise_income", "Raise income, fix everything", "Lifts every payment in. Every sum agrees, even the interest."),
    ("padding", "Add made-up income", "Adds invented payments in. Every sum agrees."),
    ("round_trip", "Borrow a balance", "Money comes in and leaves a few days later. Every sum agrees."),
    ("copied_month", "Copy a good month", "Pastes a strong month over a weak one. Every sum agrees."),
    ("hide_payment", "Delete a regular payment", "Removes the largest regular payment out. Every sum agrees."),
]
KEYS = [t[0] for t in TRICKS]


def ordinal(d):
    return date(int(d[:4]), int(d[5:7]), int(d[8:10])).toordinal()


def is_interest(r):
    return r["text"] in ("Interest", "Penalty interest")


def months_of(st):
    """Every month from the first day of the statement to the last."""
    y, m = int(st["from"][:4]), int(st["from"][5:7])
    out = []
    while f"{y}-{m:02d}" <= st["to"][:7]:
        out.append(f"{y}-{m:02d}")
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def month_average(rows, opening, ym):
    """Average daily balance in one month, leaving out that month's own interest."""
    nd = calendar.monthrange(int(ym[:4]), int(ym[5:]))[1]
    bal, k = opening, 0
    while k < len(rows) and rows[k]["date"][:7] < ym:
        bal = rows[k]["balance"]
        k += 1
    total, prev = 0, 1
    while k < len(rows) and rows[k]["date"][:7] == ym:
        r = rows[k]
        day = int(r["date"][8:])
        total += bal * (day - prev)
        prev = day
        bal += r["credit"] - r["debit"] if not is_interest(r) else 0
        k += 1
    return (total + bal * (nd - prev + 1)) / nd, nd


def interest_rate(docs):
    """Yearly rate implied by the interest paid. None if there is too little to judge."""
    st = docs["statement"]
    paid = weight = 0.0
    for ym in months_of(st):
        got = [r["credit"] for r in st["rows"] if r["text"] == "Interest" and r["date"][:7] == ym]
        avg, nd = month_average(st["rows"], st["opening"], ym)
        if got and avg > 0:
            paid += sum(got)
            weight += avg * nd / 365
    return (100 * paid / weight, weight) if weight > 200000 else (None, weight)


def like(new, old):
    """Round a changed amount the way the old one was rounded, so it leaves no trace."""
    for step in (10000, 1000, 100, 10):
        if old % step == 0:
            return max(step, int(new / step + 0.5) * step)
    return max(1, int(new + 0.5))


def month_rates(rows, opening):
    """Yearly rate behind each month's interest row."""
    out = {}
    for r in rows:
        if r["text"] == "Interest":
            avg, nd = month_average(rows, opening, r["date"][:7])
            out[r["date"][:7]] = r["credit"] * 365 / avg / nd if avg > 0 else 0.0494
    return out


def settle_real(rows, opening, rates=None):
    """Redo the balances, and the interest too when the monthly rates are given."""
    if rates is not None:
        for r in rows:
            if r["text"] == "Interest":
                r["credit"] = 0
        run(rows, opening)
        for r in rows:
            if r["text"] == "Interest":
                avg, nd = month_average(rows, opening, r["date"][:7])
                r["credit"] = max(0, int(avg * nd / 365 * rates.get(r["date"][:7], 0.0494) / 10 + 0.5)) * 10
                run(rows, opening)
    return run(rows, opening)


def run(rows, opening):
    b = opening
    for i, r in enumerate(rows):
        b += r["credit"] - r["debit"]
        r["balance"] = b
        r["n"] = i + 1
    return rows


def close(docs, rates=None):
    st = docs["statement"]
    settle_real(st["rows"], st["opening"], rates)
    st["closing"] = st["rows"][-1]["balance"]
    st["debits"] = sum(r["debit"] for r in st["rows"])
    st["credits"] = sum(r["credit"] for r in st["rows"])
    return docs


def put(rows, day, text, debit, credit):
    k = 0
    while k < len(rows) and (rows[k]["date"] < day or (rows[k]["date"] == day and not is_interest(rows[k]))):
        k += 1
    rows.insert(k, {"n": 0, "date": day, "ref": "", "text": text, "debit": debit, "credit": credit, "balance": 0})


def regular_out(rows):
    """The fixed payment out that costs the most: same text and amount, three months or more."""
    seen = {}
    for r in rows:
        if r["debit"] and r["text"].startswith("Transfer out"):
            seen.setdefault((r["text"], r["debit"]), set()).add(r["date"][:7])
    best = sorted((-k[1] * len(v), k) for k, v in seen.items() if len(v) >= 3)
    return best[0][1] if best else None


def fits_real(trick, docs):
    rows = docs["statement"]["rows"]
    if trick == "hide_payment":
        return regular_out(rows) is not None
    return any(r["credit"] and not is_interest(r) for r in rows)


def alter_real(original, trick, seed):
    """Alter a copy of a real statement. Used only to train and test Parakh."""
    g = Rng(seed * 104729 + KEYS.index(trick))
    docs = copy.deepcopy(original)
    st = docs["statement"]
    rows = st["rows"]
    rate = month_rates(rows, st["opening"])
    money_in = [r for r in rows if r["credit"] and not is_interest(r)]
    income = sum(r["credit"] for r in money_in) / 6
    factor = 1.25 + 0.45 * g.next()
    months = months_of(st)
    if trick == "one_amount":
        r = g.pick([r for r in rows if not is_interest(r)])
        side = "credit" if r["credit"] else "debit"
        r[side] += g.int(1, 60) * 10000
        return docs
    if trick == "one_balance":
        r = rows[g.int(0, len(rows) - 1)]
        r["balance"] += g.int(1, 60) * 10000
        return docs
    if trick in ("income_no_interest", "raise_income"):
        for r in money_in:
            r["credit"] = like(r["credit"] * factor, r["credit"])
        return close(docs, None if trick == "income_no_interest" else rate)
    if trick == "one_fixed":
        r = g.pick(money_in)
        r["credit"] = like(r["credit"] * (1.3 + 1.7 * g.next()), r["credit"])
        return close(docs, rate)
    if trick == "padding":
        for ym in months:
            for _ in range(g.int(1, 2)):
                put(rows, f"{ym}-{g.int(3, 26):02d}", g.pick(["Transfer in", "Cash deposit"]), 0, max(1, int(income * (0.12 + 0.25 * g.next()) / 10000 + 0.5)) * 10000)
    elif trick == "round_trip":
        for ym in months[g.int(0, 2):]:
            amt = max(1, int(income * (0.5 + 0.9 * g.next()) / 10000 + 0.5)) * 10000
            d = g.int(2, 16)
            put(rows, f"{ym}-{d:02d}", "Transfer in", 0, amt)
            put(rows, f"{ym}-{d + g.int(4, 11):02d}", "Transfer out", amt, 0)
    elif trick == "copied_month":
        left = {ym: sum(r["credit"] - r["debit"] for r in rows if r["date"][:7] == ym and not is_interest(r)) for ym in months}
        ranked = sorted(months, key=lambda k: (left[k], k))
        best = ranked[-1]
        for weak in ranked[: g.int(2, 3)]:
            source = [r for r in rows if r["date"][:7] == best and not is_interest(r)]
            keep = [r for r in rows if r["date"][:7] != weak or is_interest(r)]
            for r in source:
                put(keep, f"{weak}-{min(int(r['date'][8:]), 28):02d}", r["text"], r["debit"], r["credit"])
            rows[:] = keep
    elif trick == "hide_payment":
        gone = regular_out(rows)
        rows[:] = [r for r in rows if (r["text"], r["debit"]) != gone]
    return close(docs, rate)


# ---- what a real statement looks like, in twenty-two numbers ----
NAMES = [
    ("round_in", "large round sums coming in"), ("in_out", "money that comes in and soon leaves"), ("repeat_var", "everyday payments repeated exactly"),
    ("left_over", "money left over each month"), ("cash_out", "cash taken out next to income"), ("fixed_out", "fixed payments next to income"),
    ("growth", "how fast the balance grows"), ("low", "the lowest balance next to income"), ("high", "the highest balance next to income"),
    ("in_count", "how many payments come in"), ("out_count", "how many payments go out"), ("in_spread", "how much income differs between months"),
    ("out_spread", "how much spending differs between months"), ("biggest_in", "one very large payment in"), ("days_match", "months that share the same dates"),
    ("rate", "the interest rate the balances imply"), ("round_out", "round sums going out"), ("in_kinds", "different kinds of money in"),
    ("turnover", "money moved next to the average balance"), ("in_dates", "how regular the income dates are"), ("small_in", "small payments in beside a main income"),
    ("cents_in", "income in uneven amounts"),
]


def features_real(docs):
    st = docs["statement"]
    rows = [r for r in st["rows"] if not is_interest(r)]
    months = months_of(st)
    n = len(months)
    ins, outs = [r for r in rows if r["credit"]], [r for r in rows if r["debit"]]
    tin, tout = sum(r["credit"] for r in ins), sum(r["debit"] for r in outs)
    inc = max(tin / n, 100.0)
    pairs = 0
    for r in ins:
        d0 = ordinal(r["date"])
        if any(o["debit"] == r["credit"] and 0 <= ordinal(o["date"]) - d0 <= 14 for o in outs):
            pairs += r["credit"]
    fixed, var = {}, {}
    for r in outs:
        (fixed if r["text"].startswith("Transfer out") or r["text"] == "Statement fee" else var).setdefault((r["text"], r["debit"]), set()).add(r["date"][:7])
    rep = sum(len(v) - 1 for v in var.values())
    fixed_sum = sum(k[1] * len(v) for k, v in fixed.items())
    cash = sum(r["debit"] for r in outs if r["text"] in ("Cash withdrawal", "Card withdrawal"))
    bal = [r["balance"] for r in st["rows"]]
    by_in, by_out, dates = {m: 0 for m in months}, {m: 0 for m in months}, {m: set() for m in months}
    for r in rows:
        m = r["date"][:7]
        by_in[m] += r["credit"]
        by_out[m] += r["debit"]
        dates[m].add((r["date"][8:], r["credit"], r["debit"]))
    same = max((len(dates[a] & dates[b]) / max(1, min(len(dates[a]), len(dates[b]))) for i, a in enumerate(months) for b in months[i + 1:]), default=0.0)
    avg = sum(month_average(st["rows"], st["opening"], m)[0] for m in months) / n
    rate, _ = interest_rate(docs)
    top = max((r["credit"] for r in ins), default=0)

    def spread(d):
        v = list(d.values())
        mean = sum(v) / len(v)
        return min(math.sqrt(sum((x - mean) ** 2 for x in v) / len(v)) / max(mean, 100.0), 3.0)
    days = [int(r["date"][8:]) for r in ins]
    mean_day = sum(days) / len(days) if days else 0.0
    return [
        sum(r["credit"] for r in ins if r["credit"] % 10000 == 0) / max(tin, 100), min(pairs / n / inc, 3.0), min(rep, 20) / 20.0,
        max(-3.0, min((tin - tout) / n / inc, 1.0)), min(cash / n / inc, 4.0), min(fixed_sum / n / inc, 4.0),
        max(-5.0, min((st["closing"] - st["opening"]) / inc, 6.0)), max(-3.0, min(min(bal) / inc, 10.0)), max(-3.0, min(max(bal) / inc, 20.0)),
        len(ins) / n, len(outs) / n, spread(by_in), spread(by_out), top / inc, same,
        -1.0 if rate is None else max(0.0, min(rate, 12.0)),
        sum(r["debit"] for r in outs if r["debit"] % 10000 == 0) / max(tout, 100), float(len({r["text"] for r in ins})),
        min((tin + tout) / n / max(avg, 1000.0), 20.0) if avg > 0 else 20.0,
        min(math.sqrt(sum((d - mean_day) ** 2 for d in days) / len(days)), 15.0) if days else 15.0,
        sum(1 for r in ins if r["credit"] < top * 0.5) / max(1, len(ins)),
        sum(1 for r in ins if r["credit"] % 1000) / max(1, len(ins)),
    ]


# ---- facts about a loan, taken only from the statement before it ----
def loan_facts(docs, payment, months):
    """Five numbers with no currency in them, so any bank's statement can be scored."""
    st = docs["statement"]
    ms = months_of(st)
    interest = ("INT/", "Interest", "Penalty interest")
    money_in = sum(r["credit"] for r in st["rows"] if not r["text"].startswith(interest)) / len(ms)
    avg = sum(month_average(st["rows"], st["opening"], m)[0] for m in ms) / len(ms)
    bal = [r["balance"] for r in st["rows"]]
    pay = max(payment, 100)
    return {
        "share": min(pay / max(money_in, 100.0), 4.0),
        "cushion": max(-5.0, min(avg / pay, 40.0)),
        "low": max(-5.0, min(min(bal) / pay, 15.0)),
        "swing": min((max(bal) - min(bal)) / max(avg, 1000.0), 30.0),
        "months": months,
    }


# ---- the pattern model for real statements ----
class Pattern:
    """160 small trees, trained on real statements and on altered copies of them (train_real.py)."""

    def __init__(self):
        self.m = json.loads((HERE / "real_model.json").read_text(encoding="utf-8"))["pattern"]

    def look(self, docs):
        x = features_real(docs)
        total, push = 0.0, [0.0] * len(x)
        for t in self.m["trees"]:
            while isinstance(t, list):
                i = t[0]
                nxt = t[2] if x[i] <= t[1] else t[3]
                push[i] += (nxt[4] if isinstance(nxt, list) else nxt) - t[4]
                t = nxt
            total += t
        order = sorted(range(len(x)), key=lambda i: (-push[i], i))
        reasons = [{"name": NAMES[i][0], "text": NAMES[i][1], "push": push[i], "above": x[i] > self.m["middle"][i]} for i in order[:3] if push[i] > 0.3]
        return {"flag": total > self.m["line"], "ready": True, "score": total, "line": self.m["line"], "reasons": reasons, "like": None}
