"""Affordability and the risk score.

The risk model learned from 682 real loans at a Czech bank (606 repaid, 76
not), using only the statement from before each loan. Every tree has a single
split, so the points for each fact are exact and add up to the score.
"""
import json
import re
from bisect import bisect_left
from pathlib import Path

from .bank import instalment
from .checks import salary_rows
from .real import is_interest, loan_facts, months_of

DATA = Path(__file__).parent.parent / "data"
TABLE = json.loads((DATA / "real_model.json").read_text(encoding="utf-8"))["risk"]
LIMIT = 50  # per cent of take-home pay, sample policy 3.1
LABEL = {
    "share": "Instalment next to money coming in",
    "cushion": "Average balance next to the instalment",
    "low": "Lowest balance next to the instalment",
    "swing": "How much the balance swings",
    "months": "Length of the loan",
}
LOAN = re.compile(r"^ACH/EMI|\bEMI\b|loan payment", re.I)


def seen_loans(docs):
    last = {}
    for r in docs["statement"]["rows"]:
        if LOAN.search(r["text"]) and r["debit"] and not r["text"].startswith("CHG/"):
            last[r["text"]] = r["debit"]
    return sum(last.values())


def take_home(docs):
    """Average monthly pay. A real 1990s statement doesn't label pay, so all money in counts."""
    st = docs["statement"]
    if docs.get("kind") == "real":
        return sum(r["credit"] for r in st["rows"] if not is_interest(r)) // len(months_of(st))
    pays = [r["credit"] for r in salary_rows(docs)]
    return sum(pays) // len(pays) if pays else 0


def new_payment(docs):
    f = docs["form"]
    return f["payment"] if f.get("payment") else instalment(f["amount"], f["months"])


def afford(docs):
    f, pay = docs["form"], take_home(docs)
    old = max(f.get("emis", 0), seen_loans(docs))
    new = new_payment(docs)
    tenths = -(-(old + new) * 1000 // pay) if pay else 9990  # rounded up, so 50.04 never passes as 50
    pct = tenths // 10 if tenths % 10 == 0 else tenths / 10
    room = pay * LIMIT // 100 - old
    best, step = 0, 1000000
    if not f.get("payment"):
        while best < f["amount"] and instalment(best + step, f["months"]) <= room:
            best += step
    return {"pay": pay, "old": old, "new": new, "total": old + new, "percent": pct, "limit": LIMIT, "fits": pct <= LIMIT, "best": best, "asked": f["amount"], "months": f["months"]}


def score(docs):
    f = loan_facts(docs, new_payment(docs), docs["form"]["months"])
    pts = {k: TABLE["steps"][k]["points"][bisect_left(TABLE["steps"][k]["cuts"], f[k])] for k in TABLE["facts"]}
    raw = TABLE["base"] + sum(pts.values())
    band = 1 + sum(raw > x for x in TABLE["lines"])
    bad, of = TABLE["bad_by_band"][band - 1]
    reasons = [{"name": k, "label": LABEL[k], "points": pts[k], "value": round(f[k], 2)} for k in sorted(pts, key=lambda k: (-abs(pts[k]), k)) if pts[k]]
    odd = [LABEL[k].lower() for k in TABLE["facts"] if not TABLE["range"][k][0] <= f[k] <= TABLE["range"][k][1]]
    return {"band": band, "outside": odd, "bad": bad, "of": of, "base": TABLE["base"], "raw": raw, "reasons": reasons}
