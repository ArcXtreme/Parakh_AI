"""What a file looks like when every sum agrees: fifteen numbers about its pattern."""
from .checks import salary_rows

NAMES = [
    ("other_income", "money in that isn't salary"),
    ("round_income", "large round sums coming in"),
    ("in_and_out", "money that comes in and soon leaves"),
    ("repeat_rows", "payments repeated to the paisa"),
    ("left_over", "money left over each month"),
    ("spend_share", "everyday spending next to salary"),
    ("fixed_share", "rent and family support next to salary"),
    ("cash_share", "cash taken out next to salary"),
    ("new_payers", "how often the same payer sends money"),
    ("growth", "how fast the balance grows"),
    ("low_point", "the lowest balance next to salary"),
    ("month_swing", "how much months differ from each other"),
    ("pay_change", "a salary that jumps between months"),
    ("fixed_change", "a fixed payment that changes"),
    ("biggest_in", "one very large payment in"),
]


def features(docs):
    st = docs["statement"]
    rows = [r for r in st["rows"] if not r["text"].startswith("INT/")]
    pays = [r["credit"] for r in salary_rows(docs)]
    pay = sum(pays) / len(pays) if pays else 1.0
    n = 6.0
    other = [r for r in rows if r["credit"] and "SALARY" not in r["text"]]
    debits = [r for r in rows if r["debit"]]
    other_sum = sum(r["credit"] for r in other)
    rounds = sum(r["credit"] for r in other if r["credit"] % 50000 == 0 and r["credit"] >= 200000)
    pairs = 0
    for r in other:
        if r["credit"] < 200000:
            continue
        day = _ord(r["date"])
        for d in debits:
            if d["debit"] == r["credit"] and 0 <= _ord(d["date"]) - day <= 14:
                pairs += r["credit"]
                break
    seen, repeats = {}, 0
    for r in debits:
        if r["debit"] % 100 or r["text"].startswith("UPI/POWER"):
            key = (r["text"], r["debit"])
            repeats += seen.get(key, 0)
            seen[key] = seen.get(key, 0) + 1
    fixed = sum(r["debit"] for r in debits if "RENT" in r["text"] or "HOME FAMILY" in r["text"])
    cash = sum(r["debit"] for r in debits if r["text"].startswith("ATM/"))
    ach = sum(r["debit"] for r in debits if r["text"].startswith("ACH/"))
    all_debit = sum(r["debit"] for r in debits)
    everyday = all_debit - fixed - cash - ach - pairs
    payers = {}
    for r in other:
        payers[r["text"]] = payers.get(r["text"], 0) + 1
    net = {}
    for r in rows:
        net[r["date"][:7]] = net.get(r["date"][:7], 0) + r["credit"] - r["debit"]
    vals = list(net.values())
    regular = {}
    for r in debits:
        if "RENT" in r["text"] or "HOME FAMILY" in r["text"] or r["text"].startswith("ACH/"):
            regular.setdefault(r["text"], []).append(r["debit"])
    change = max((max(v) / min(v) - 1 for v in regular.values()), default=0.0)
    low = min(r["balance"] for r in st["rows"])
    return [
        min(other_sum / n / pay, 2.0),
        min(rounds / n / pay, 2.0),
        min(pairs / n / pay, 2.0),
        min(repeats, 12) / 12,
        max(-1.0, min((pay * n + other_sum - all_debit) / n / pay, 1.5)),
        min(everyday / n / pay, 2.0),
        min(fixed / n / pay, 2.0),
        min(cash / n / pay, 1.0),
        max(payers.values(), default=0) / 6,
        max(-3.0, min((st["closing"] - st["opening"]) / pay, 6.0)) / 3,
        max(0.0, min(low / pay, 5.0)) / 2,
        min((max(vals) - min(vals)) / pay, 3.0) if vals else 0.0,
        min(max(pays) / min(pays) - 1, 2.0) if pays else 0.0,
        min(change, 2.0),
        min(max((r["credit"] for r in other), default=0) / pay, 3.0),
    ]


_CUM = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]


def _ord(d):
    return _CUM[int(d[5:7]) - 1] + int(d[8:10])
