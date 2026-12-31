"""Turn the bank's raw tables into statements.

Get the tables first:  python real_data.py --download
They are public, anonymised records of a Czech bank (PKDD'99 Discovery
Challenge, prepared by Petr Berka and Marta Sochorova). They are about 70 MB,
so they are not in this project.
"""
import csv
import sys
import urllib.request
from calendar import monthrange
from collections import defaultdict
from pathlib import Path

from parakh.real import LABEL, TEXT, TOLERANCE

RAW = Path(__file__).parent / "data" / "raw"
SOURCE = "https://raw.githubusercontent.com/zhouxu-ds/loan-default-prediction/main/data/"


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    for f in ("trans.asc", "loan.asc"):
        print("getting", f)
        urllib.request.urlretrieve(SOURCE + f, RAW / f)


def order_day(day, start):
    """The file doesn't keep the order inside a day. Find one where the balance follows."""
    left, out, b = day[:], [], start

    def go(b, left, out, steps):
        steps[0] += 1
        if not left:
            return out
        if steps[0] > 3000:
            return None
        for i, r in enumerate(left):
            if abs(r["balance"] - b - r["credit"] + r["debit"]) <= TOLERANCE:
                done = go(r["balance"], left[:i] + left[i + 1:], out + [r], steps)
                if done:
                    return done
        return None
    done = go(start, left, [], [0])
    if done:
        return done
    while left:
        i = next((i for i, r in enumerate(left) if abs(r["balance"] - b - r["credit"] + r["debit"]) <= TOLERANCE), 0)
        r = left.pop(i)
        out.append(r)
        b = r["balance"]
    return out


def accounts(raw=RAW):
    """Every account as a list of rows in printed order."""
    acc = defaultdict(list)
    with open(raw / "trans.asc", encoding="latin-1", newline="") as f:
        for t in csv.DictReader(f, delimiter=";"):
            k, amt = t["k_symbol"].strip(), round(float(t["amount"]) * 100)
            text = "Interest" if k == "UROK" else "Penalty interest" if k == "SANKC. UROK" else "Statement fee" if k == "SLUZBY" else TEXT.get((t["type"], t["operation"]), "Payment")
            if k in LABEL:
                text += ", " + LABEL[k]
            d = t["date"]
            acc[int(t["account_id"])].append({"id": int(t["trans_id"]), "date": f"19{d[:2]}-{d[2:4]}-{d[4:]}", "text": text,
                                              "debit": 0 if t["type"] == "PRIJEM" else amt, "credit": amt if t["type"] == "PRIJEM" else 0, "balance": round(float(t["balance"]) * 100)})
    out = {}
    for a, rows in acc.items():
        rows.sort(key=lambda r: (r["date"], r["id"]))
        done, b, i = [], 0, 0
        while i < len(rows):
            j = i
            while j < len(rows) and rows[j]["date"] == rows[i]["date"]:
                j += 1
            done += order_day(rows[i:j], b)
            b, i = done[-1]["balance"], j
        out[a] = done
    return out


def add_months(ym, k):
    n = int(ym[:4]) * 12 + int(ym[5:]) - 1 + k
    return f"{n // 12}-{n % 12 + 1:02d}"


def statement(rows, start, months, account):
    """Cut some whole months out of an account."""
    end = add_months(start, months - 1)
    before = [r for r in rows if r["date"][:7] < start]
    inside = [r for r in rows if start <= r["date"][:7] <= end]
    if not inside:
        return None
    opening = before[-1]["balance"] if before else 0
    lines = [{"n": i + 1, "date": r["date"], "ref": "", "text": r["text"], "debit": r["debit"], "credit": r["credit"], "balance": r["balance"]} for i, r in enumerate(inside)]
    return {"id": f"CZ-{account}-{start}", "kind": "real", "account": account, "currency": "Kč",
            "form": {}, "slips": [],
            "statement": {"bank": "A real Czech bank, anonymised", "holder": f"Account {account}", "from": start + "-01", "to": f"{end}-{monthrange(int(end[:4]), int(end[5:]))[1]}", "opening": opening,
                          "closing": lines[-1]["balance"], "debits": sum(r["debit"] for r in lines), "credits": sum(r["credit"] for r in lines), "rows": lines}}


def statements(acc, least=15):
    """Every full six-month statement, counted back from December 1998."""
    for a, rows in acc.items():
        first, start = rows[0]["date"][:7], "1998-07"
        while start >= first:
            s = statement(rows, start, 6, a)
            if s and len(s["statement"]["rows"]) >= least and len({r["date"][:7] for r in s["statement"]["rows"]}) == 6:
                yield s
            start = add_months(start, -6)


def loans(acc, raw=RAW):
    """Each loan with up to six months of statement from before it started."""
    with open(raw / "loan.asc", encoding="latin-1", newline="") as f:
        for t in csv.DictReader(f, delimiter=";"):
            a, d = int(t["account_id"]), t["date"]
            month = f"19{d[:2]}-{d[2:4]}"  # the month the loan began is left out entirely
            first = acc[a][0]["date"][:7]
            start = max(add_months(month, -6), first)
            if start >= month:
                continue
            n = (int(month[:4]) - int(start[:4])) * 12 + int(month[5:]) - int(start[5:])
            s = statement(acc[a], start, n, a)
            if s:
                s["form"] = {"amount": round(float(t["amount"]) * 100), "months": int(t["duration"]), "payment": round(float(t["payments"]) * 100), "date": f"19{d[:2]}-{d[2:4]}-{d[4:]}"}
                yield s, int(t["status"] in "BD"), t["status"]


if __name__ == "__main__":
    if "--download" in sys.argv:
        download()
    else:
        print(__doc__)
