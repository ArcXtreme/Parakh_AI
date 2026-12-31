"""Document checks. Each one reads only the papers that were handed in.

A finding carries the rows and numbers it rests on, so the credit note can
point at them. Kinds:
  tamper   two parts of the papers contradict each other
  concern  a credit fact the officer should weigh, not a sign of editing
"""
import re
from datetime import date

from .bank import CHANNEL, MON, QUARTERS, quarter_interest


def rs(paise):
    """Rupees with Indian grouping: 1234567.5 -> 12,34,567.50"""
    neg, paise = paise < 0, abs(paise)
    r, p = divmod(paise, 100)
    s = str(r)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + "₹" + s + (f".{p:02d}" if p else "")


def finding(check, kind, title, why, rows=(), facts=None):
    return {"check": check, "kind": kind, "title": title, "why": why, "rows": list(rows), "facts": facts or {}}


def check_balance(docs):
    st = docs["statement"]
    rows, out = st["rows"], []
    prev, slack = st["opening"], docs.get("tolerance", 0)
    gaps = []
    for r in rows:
        want = prev + r["credit"] - r["debit"]
        if abs(r["balance"] - want) > slack:
            gaps.append((r, r["balance"] - want, want))
        prev = r["balance"]
    i = 0
    while i < len(gaps):
        r, d, want = gaps[i]
        nxt = gaps[i + 1] if i + 1 < len(gaps) else None
        if nxt and nxt[0]["n"] == r["n"] + 1 and abs(nxt[1] + d) <= 2 * slack:
            out.append(finding(
                "balance", "tamper", f"Row {r['n']}: the balance was changed",
                f"It says {rs(r['balance'])}, but the rows on both sides only work with {rs(want)}.",
                [r["n"]], {"row": r["n"], "shown": r["balance"], "expected": want, "field": "balance"}))
            i += 2
            continue
        if r is rows[-1] and st["closing"] is not None and abs(st["closing"] - want) <= slack:
            out.append(finding(
                "balance", "tamper", f"Row {r['n']}: the balance was changed",
                f"It says {rs(r['balance'])}, but the row before it and the summary both give {rs(want)}.",
                [r["n"]], {"row": r["n"], "shown": r["balance"], "expected": want, "field": "balance"}))
            i += 1
            continue
        side = "credit" if r["credit"] else "debit"
        true = r[side] + (d if side == "credit" else -d)
        moved = f"the balance moved by {rs(true)}" if true >= 0 else "the balance moved the other way"
        out.append(finding(
            "balance", "tamper", f"Row {r['n']}: the {side} doesn't match the balance",
            f"The {side} says {rs(r[side])}, but {moved}.",
            [r["n"]], {"row": r["n"], "shown": r[side], "expected": max(true, 0), "field": side}))
        i += 1
    return out


def kind(docs):
    """invented: the demo bank. real: the anonymised Czech records. upload: any other bank's file."""
    return docs.get("kind", "invented")


def not_possible(name, docs):
    """Why a check can't be done on this file, or None if it can."""
    if name == "references" and not any(r["ref"] for r in docs["statement"]["rows"]):
        return "This statement has no reference numbers."
    if name == "references" and kind(docs) != "invented":
        return "Only the demo bank's reference format is known, so this was skipped."
    if name == "interest" and kind(docs) == "upload":
        return "This bank's interest rate isn't known, so this was skipped."
    if name == "payslips" and not docs.get("slips"):
        return "No payslips were handed in."
    if name == "form" and not docs.get("form", {}).get("name"):
        return "No loan form was handed in."
    if name == "pdf" and not docs.get("pdf"):
        return "This file didn't come as a PDF."
    return None


def check_pdf(docs):
    return docs["pdf"].get("signs", []) + docs["pdf"].get("slip_signs", [])


def check_totals(docs):
    st, out = docs["statement"], []
    got = {
        "debits": sum(r["debit"] for r in st["rows"]),
        "credits": sum(r["credit"] for r in st["rows"]),
        "closing": st["rows"][-1]["balance"],
    }
    label = {"debits": "total debits", "credits": "total credits", "closing": "closing balance"}
    for k in ("credits", "debits", "closing"):
        if st.get(k) is not None and st[k] != got[k]:
            out.append(finding(
                "totals", "tamper", f"The {label[k]} figure at the top is wrong",
                f"The summary says {rs(st[k])}. The rows give {rs(got[k])}, a gap of {rs(abs(st[k] - got[k]))}.",
                [], {"field": k, "shown": st[k], "expected": got[k]}))
    return out


def check_references(docs):
    out, prev = [], None
    for r in docs["statement"]["rows"]:
        d = r["date"]
        code = r["ref"][:7]
        want = CHANNEL.get(r["text"].split("/")[0], "?") + d[2:4] + d[5:7] + d[8:10]
        if code != want:
            out.append(finding(
                "references", "tamper", f"Row {r['n']}: the reference doesn't fit",
                f"Reference {r['ref']} should start with {want} for this date and payment type.",
                [r["n"]], {"row": r["n"]}))
        elif prev and (d < prev["date"] or (d == prev["date"] and r["ref"][7:] <= prev["ref"][7:])):
            out.append(finding(
                "references", "tamper", f"Row {r['n']}: out of order",
                f"Reference {r['ref']} comes after {prev['ref']}, but the serial runs backwards.",
                [r["n"]], {"row": r["n"]}))
        prev = r
    return out


def check_interest(docs):
    st, out = docs["statement"], []
    if kind(docs) == "real":
        from .real import interest_rate
        rate, _ = interest_rate(docs)
        if rate is not None and rate < LOW_RATE:
            out.append(finding("interest", "concern", "The interest looks too small",
                               f"It works out at {rate:.1f}% a year. This bank paid close to 4.9%, so the balances may have been lower than shown.", [], {"rate": round(rate, 1)}))
        return out
    for q in QUARTERS:
        tag = f"INT/QUARTER {MON[q[0][1]]}-{MON[q[-1][1]]}"
        row = next((r for r in st["rows"] if r["text"] == tag), None)
        want = quarter_interest(st["rows"], st["opening"], q)
        if row is None:
            out.append(finding("interest", "tamper", f"No interest row for {MON[q[0][1]].title()} to {MON[q[-1][1]].title()}",
                               f"The balances shown would have earned {rs(want)}.", [], {"expected": want}))
            continue
        if abs(row["credit"] - want) > 100:
            y, m = q[0]
            y2, m2 = q[-1]
            days = (date(y2 + (m2 == 12), m2 % 12 + 1, 1) - date(y, m, 1)).days
            implied = int(row["credit"] * 36500 / 3 / days / 100 + 0.5) * 100
            shown = int(want * 36500 / 3 / days / 100 + 0.5) * 100
            out.append(finding(
                "interest", "tamper", f"Row {row['n']}: the interest gives it away",
                f"The bank paid {rs(row['credit'])}, which fits an average balance near {rs(implied)}. "
                f"This statement shows an average near {rs(shown)}, which would earn {rs(want)}.",
                [row["n"]], {"row": row["n"], "shown": row["credit"], "expected": want, "implied_average": implied, "shown_average": shown}))
    return out


PAY = re.compile(r"\b(?:SALARY|SAL|PAYROLL|WAGES)\b", re.I)


def salary_rows(docs):
    return [r for r in docs["statement"]["rows"] if r["credit"] and PAY.search(r["text"])]


def check_payslips(docs):
    out = []
    pays = {r["date"][:7]: r for r in salary_rows(docs)}
    for s in docs["slips"]:
        m = MON[int(s["month"][5:])].title()
        net = s["gross"] - s["pf"] - s["pt"] - s["tds"] if s["gross"] else s["net"]
        if net != s["net"]:
            out.append(finding("payslips", "tamper", f"{m} payslip doesn't add up",
                               f"Gross less deductions is {rs(net)}, but the slip says {rs(s['net'])}.",
                               [], {"month": s["month"], "shown": s["net"], "expected": net}))
        if s["basic"] and s["pf"] and s["pf"] != s["basic"] * 12 // 100:
            out.append(finding("payslips", "tamper", f"{m} payslip has the wrong PF",
                               f"12% of basic pay is {rs(s['basic'] * 12 // 100)}, but the slip takes {rs(s['pf'])}.",
                               [], {"month": s["month"], "shown": s["pf"], "expected": s["basic"] * 12 // 100}))
        r = pays.get(s["month"])
        if r is None:
            out.append(finding("payslips", "tamper", f"No {m} salary in the statement",
                               f"The payslip shows {rs(s['net'])}, but no salary was credited that month.",
                               [], {"month": s["month"], "shown": s["net"], "expected": 0}))
        elif r["credit"] != s["net"]:
            out.append(finding("payslips", "tamper", f"Row {r['n']}: salary and payslip disagree",
                               f"The statement shows {rs(r['credit'])} for {m}. The payslip says {rs(s['net'])}.",
                               [r["n"]], {"row": r["n"], "month": s["month"], "shown": r["credit"], "expected": s["net"]}))
    return out


def check_form(docs):
    f, out = docs["form"], []
    if docs["statement"]["holder"] and f["name"].lower() != docs["statement"]["holder"].lower():
        out.append(finding("form", "tamper", "The names don't match",
                           f"The form is for {f['name']}. The account belongs to {docs['statement']['holder']}.", [], {}))
    pays = [r["credit"] for r in salary_rows(docs)][-3:]
    avg = sum(pays) // len(pays) if pays else 0
    said = {s["employer"] for s in docs["slips"] if s.get("employer")}
    if f.get("employer") and said and f["employer"].lower() not in {e.lower() for e in said}:
        out.append(finding("form", "tamper", "The employers don't match", f"The form says {f['employer']}. The payslip says {sorted(said)[0]}.", [], {}))
    if pays and f.get("income", 0) > avg + 10000 and f["income"] > avg * 1.03:
        out.append(finding("form", "tamper", "The form overstates income",
                           f"The form says {rs(f['income'])} a month. Salary credits average {rs(avg)}.",
                           [], {"shown": f["income"], "expected": avg}))
    seen = {}
    for r in docs["statement"]["rows"]:
        if r["text"].startswith("ACH/EMI") and r["debit"]:
            seen.setdefault(r["text"], []).append(r)
    total = sum(v[-1]["debit"] for v in seen.values())
    if total > f.get("emis", 0):
        rows = [v[-1]["n"] for v in seen.values()]
        out.append(finding("form", "concern", "A loan is missing from the form",
                           f"The statement shows loan payments of {rs(total)} a month. The form declares {rs(f.get('emis', 0))}.",
                           rows, {"row": rows[0], "shown": f.get("emis", 0), "expected": total}))
    fees = [r for r in docs["statement"]["rows"] if r["text"] == "CHG/EMI RETURN FEE"]
    if fees and not seen:
        out.append(finding("form", "tamper", f"Row {fees[0]['n']}: a loan fee with no loan",
                           "The bank charged a fee for a bounced loan payment, but no loan payments are shown.",
                           [r["n"] for r in fees], {"row": fees[0]["n"]}))
    elif fees:
        out.append(finding("form", "concern", "A loan payment bounced",
                           f"The bank charged {rs(fees[0]['debit'])} for a returned payment on row {fees[0]['n']}.",
                           [r["n"] for r in fees], {"row": fees[0]["n"], "shown": fees[0]["debit"]}))
    return out


LOW_RATE = 3.5  # 199 in 200 real statements imply more than this
CHECKS = {
    "balance": check_balance,
    "totals": check_totals,
    "references": check_references,
    "interest": check_interest,
    "payslips": check_payslips,
    "form": check_form,
    "pdf": check_pdf,
}


def run_checks(docs, names=None):
    out = [f for n in (names or CHECKS) if not not_possible(n, docs) for f in CHECKS[n](docs)]
    return [in_currency(f, docs) for f in out]


def in_money(text, docs):
    """The Czech records are in koruna, not rupees."""
    if docs.get("currency") != "Kč":
        return text
    return re.sub(r"₹(\d[\d,]*\d|\d)", lambda m: f"Kč {int(m.group(1).replace(',', '')):,}", text)


def in_currency(f, docs):
    return {**f, "title": in_money(f["title"], docs), "why": in_money(f["why"], docs)}


def tampered(docs):
    return [f for f in run_checks(docs) if f["kind"] == "tamper"]
