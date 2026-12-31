"""The challenger: an agent that alters made-up files to test Parakh.

It works only on invented data in memory. It never touches a real bank's
format and never writes out a document. It keeps score of which tricks got
past Parakh and leans towards those (a UCB bandit).
"""
import copy
import math

from .bank import CHANNEL, MONTHS, header, last_day, make_case, make_slip, renumber, settle, running
from .rng import Rng

PAYER = ["R K TRADERS", "SHREE AGENCY", "OM SERVICES", "JAI ENTERPRISE", "NEW INDIA STORE"]

TACTICS = [
    ("one_credit", "Raise one credit", "Changes a single credit and leaves the rest alone."),
    ("one_balance", "Raise one balance", "Changes a single balance and leaves the rest alone."),
    ("salary_balances", "Raise salaries, redo balances", "Lifts every salary and recomputes the balances, but forgets the summary."),
    ("salary_totals", "Redo the summary too", "Also fixes the totals at the top, but forgets the payslips."),
    ("salary_slips", "Redo the payslips too", "Fixes payslips and form as well, but forgets the bank's interest."),
    ("perfect_raise", "Raise salaries, fix everything", "Every sum agrees. Only the spending pattern looks odd."),
    ("padding", "Add made-up income", "Adds invented payments from traders. Every sum agrees."),
    ("round_trip", "Borrow a balance", "Shows money coming in and leaving a few days later, to lift the balance."),
    ("copied_month", "Copy a good month", "Pastes a strong month over a weak one. Every sum agrees."),
    ("hide_loan", "Delete a loan", "Removes every loan payment and declares none. Every sum agrees."),
]
KEYS = [t[0] for t in TACTICS]


def _salaries(rows):
    return [r for r in rows if "SALARY" in r["text"]]


def _insert(rows, day, channel, text, debit, credit, g):
    """Slip a row in with a reference that looks right for its day."""
    same = [r for r in rows if r["date"] == day]
    taken = {r["ref"][7:] for r in same}
    serial = g.int(1000, 89000)
    while f"{serial:05d}" in taken:
        serial += 1
    new = {"n": 0, "date": day, "ref": f"{CHANNEL[channel]}{day[2:4]}{day[5:7]}{day[8:10]}{serial:05d}",
           "text": f"{channel}/{text}", "debit": debit, "credit": credit, "balance": 0}
    k = 0
    while k < len(rows) and (rows[k]["date"] < day or (rows[k]["date"] == day and rows[k]["ref"][7:] < new["ref"][7:])):
        k += 1
    rows.insert(k, new)


def _close(docs, summary=True, interest=True):
    st = docs["statement"]
    if interest:
        settle(st["rows"], st["opening"])
    else:
        running(st["rows"], st["opening"])
    renumber(st["rows"])
    if summary:
        st.update(header(st["rows"], st["opening"]))
    return docs


def _raise_pay(docs, factor, slips):
    for r in _salaries(docs["statement"]["rows"]):
        r["credit"] = int(r["credit"] * factor / 100 + 0.5) * 100
    if slips:
        by = {r["date"][:7]: r["credit"] for r in _salaries(docs["statement"]["rows"])}
        for i, s in enumerate(docs["slips"]):
            t = make_slip(int(s["gross"] * factor / 10000 + 0.5) * 10000)
            t["month"] = s["month"]
            docs["slips"][i] = t
            for r in _salaries(docs["statement"]["rows"]):
                if r["date"][:7] == s["month"]:
                    r["credit"] = t["net"]
        nets = [s["net"] for s in docs["slips"]]
        docs["form"]["income"] = sum(nets) // len(nets) // 100 * 100


def repair(docs, level):
    """Used when a person edits a file: redo the sums as far as they ask.

    0 leaves everything, 1 redoes balances, 2 also the summary, 3 also interest.
    """
    if level:
        _close(docs, summary=level > 1, interest=level > 2)
    return docs


def fits(tactic, case):
    return tactic != "hide_loan" or case["form"]["emis"] > 0


def alter(case, tactic, seed):
    """Return an altered copy. The original is left as it was."""
    g = Rng(seed * 104729 + KEYS.index(tactic))
    docs = copy.deepcopy(case)
    st = docs["statement"]
    rows = st["rows"]
    pay = sum(r["credit"] for r in _salaries(rows)) // 6
    factor = 1.25 + 0.45 * g.next()
    if tactic == "one_credit":
        r = g.pick([r for r in rows if r["credit"] and not r["text"].startswith("INT")])
        r["credit"] += g.int(5, 40) * 100000
    elif tactic == "one_balance":
        r = rows[g.int(5, len(rows) - 5)]
        r["balance"] += g.int(5, 60) * 100000
    elif tactic == "salary_balances":
        _raise_pay(docs, factor, False)
        _close(docs, summary=False, interest=False)
    elif tactic == "salary_totals":
        _raise_pay(docs, factor, False)
        _close(docs, interest=False)
    elif tactic == "salary_slips":
        _raise_pay(docs, factor, True)
        _close(docs, interest=False)
    elif tactic == "perfect_raise":
        _raise_pay(docs, factor, True)
        _close(docs)
    elif tactic == "padding":
        who = [g.pick(PAYER), g.pick(PAYER)]
        for y, m in MONTHS:
            for _ in range(g.int(1, 2)):
                amt = int(pay * (0.12 + 0.25 * g.next()) / 50000 + 0.5) * 50000
                _insert(rows, f"{y}-{m:02d}-{g.int(3, 26):02d}", "UPI", "FROM " + g.pick(who), 0, amt, g)
        _close(docs)
    elif tactic == "round_trip":
        for y, m in MONTHS[g.int(0, 2):]:
            amt = int(pay * (0.5 + 0.9 * g.next()) / 100000 + 0.5) * 100000
            d, who = g.int(2, 16), g.pick(PAYER)
            _insert(rows, f"{y}-{m:02d}-{d:02d}", "UPI", "FROM " + who, 0, amt, g)
            _insert(rows, f"{y}-{m:02d}-{d + g.int(4, 11):02d}", "UPI", "TO " + who, amt, 0, g)
        _close(docs)
    elif tactic == "copied_month":
        def left(ym):
            return sum(r["credit"] - r["debit"] for r in rows if r["date"][:7] == ym and not r["text"].startswith("INT"))
        months = [f"{y}-{m:02d}" for y, m in MONTHS]
        ranked = sorted(months, key=lambda k: (left(k), k))
        best = ranked[-1]
        for weak in ranked[: g.int(2, 3)]:
            keep = [r for r in rows if r["date"][:7] != weak or "SALARY" in r["text"] or r["text"].startswith("INT")]
            last = last_day(int(weak[:4]), int(weak[5:]))
            for r in [r for r in rows if r["date"][:7] == best and "SALARY" not in r["text"] and not r["text"].startswith("INT")]:
                day = f"{weak}-{min(int(r['date'][8:]), last - 3):02d}"
                ch, text = r["text"].split("/", 1)
                _insert(keep, day, ch, text, r["debit"], r["credit"], g)
            rows[:] = keep
        _close(docs)
    elif tactic == "hide_loan":
        rows[:] = [r for r in rows if "EMI" not in r["text"]]
        docs["form"]["emis"] = 0
        _close(docs)
    return docs


class Challenger:
    """Picks the next trick from what has worked so far."""

    def __init__(self, state=None):
        self.stats = state or {k: [0, 0] for k in KEYS}  # tries, got past

    def choose(self):
        total = sum(t for t, _ in self.stats.values()) + 1

        def score(k):
            t, w = self.stats[k]
            return 9 - KEYS.index(k) * 0.01 if t == 0 else w / t + 0.55 * math.sqrt(math.log(total) / t)
        return max(KEYS, key=lambda k: (score(k), -KEYS.index(k)))

    def record(self, tactic, got_past):
        self.stats[tactic][0] += 1
        self.stats[tactic][1] += int(got_past)

    def attack(self, seed, tactic=None):
        tactic = tactic or self.choose()
        s = seed
        case = make_case(s)
        while not fits(tactic, case):
            s += 100003
            case = make_case(s)
        return tactic, case, alter(case, tactic, s)
