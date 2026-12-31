"""Made-up loan applications from an invented bank.

Everything here is invented: the bank, the people, the employers, the
reference format. All money is held as whole paise, so sums are exact.
"""
from datetime import date, timedelta

from .rng import Rng

BANK = "Nagarpur Demo Bank"
MONTHS = [(2026, 4), (2026, 5), (2026, 6), (2026, 7), (2026, 8), (2026, 9)]
MON = ["", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
FIRST = ["Asha", "Ravi", "Meena", "Imran", "Kavita", "Joseph", "Sunita", "Arjun", "Farah", "Deepak", "Lata", "Naveen", "Pooja", "Salim", "Divya", "Manoj"]
LAST = ["Verma", "Nair", "Shaikh", "Das", "Pillai", "Rao", "Khan", "Joshi", "Bora", "Thomas", "Yadav", "Kaur", "Sen", "Patil"]
EMPLOYER = ["Lotus Tools Pvt Ltd", "Bluebird Logistics", "Sarang Textiles", "Greenline Foods", "Neem Software", "Navrang Printing", "Tara Diagnostics", "Umang Retail"]
LENDER = ["Silver Moon Finance", "Marigold Capital", "Peepal Credit", "Rangoli Loans"]
SHOP = ["NAGAR BASKET", "SHARMA KIRANA", "FRESH CORNER", "MORNING DAIRY", "CITY MART"]
OTHER = ["METRO RECHARGE", "CHAI CORNER 24", "BOOK NOOK", "NAGAR PHARMACY", "FUEL STOP", "CINE HOUSE", "SHOE BAZAAR", "HOME NEEDS", "TIFFIN HUB", "AUTO SERVICE"]
FRIEND = ["ROHIT K", "NEHA S", "AMIT P", "SHREYA D", "VIKAS M", "ANU T"]
PURPOSE = ["Two-wheeler", "Home repairs", "Medical bills", "Wedding", "Laptop and course fees", "Consolidate loans"]
TENURE = [12, 18, 24, 36, 48, 60]
RATE = 14  # sample yearly interest rate for the new loan
CHANNEL = {"UPI": "U", "NEFT": "N", "ACH": "A", "ATM": "T", "INT": "I", "CHG": "C"}


def last_day(y, m):
    n = date(y + (m == 12), m % 12 + 1, 1)
    return (n - timedelta(days=1)).day


def salary_day(y, m):
    """Last weekday of the month."""
    d = date(y, m, last_day(y, m))
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d.day


def iso(y, m, d):
    return f"{y:04d}-{m:02d}-{d:02d}"


def make_slip(gross, extra=0):
    """Pay slip in paise. PF is 12% of basic pay, and basic is half of gross."""
    basic = gross // 2
    pf = basic * 12 // 100
    pt = 20000
    tds = gross * 5 // 100 if gross > 7500000 else 0
    return {"gross": gross, "basic": basic, "pf": pf, "pt": pt, "tds": tds, "net": gross - pf - pt - tds}


def instalment(principal, months, rate=RATE):
    r = rate / 1200
    p = 1.0
    for _ in range(months):
        p *= 1 + r
    return int(principal * r * p / (p - 1) / 100 + 0.5) * 100


def renumber(rows):
    for i, r in enumerate(rows):
        r["n"] = i + 1
    return rows


def running(rows, opening):
    """Fill every balance from the opening balance."""
    b = opening
    for r in rows:
        b += r["credit"] - r["debit"]
        r["balance"] = b
    return rows


def header(rows, opening):
    return {
        "opening": opening,
        "closing": rows[-1]["balance"],
        "debits": sum(r["debit"] for r in rows),
        "credits": sum(r["credit"] for r in rows),
    }


def quarter_interest(rows, opening, months):
    """Savings interest at 3% a year on each day's closing balance."""
    y, m1 = months[0]
    y2, m2 = months[-1]
    d, end = date(y, m1, 1), date(y2, m2, last_day(y2, m2))
    bal, k, total = opening, 0, 0
    # balance carried in from rows before this quarter
    while k < len(rows) and rows[k]["date"] < d.isoformat():
        bal = rows[k]["balance"]
        k += 1
    while d <= end:
        s = d.isoformat()
        while k < len(rows) and rows[k]["date"] == s:
            if not rows[k]["text"].startswith("INT/"):
                bal = rows[k]["balance"]
            k += 1
        total += bal
        d += timedelta(days=1)
    return (total * 3 + 18250) // 36500


QUARTERS = [MONTHS[:3], MONTHS[3:]]


def settle(rows, opening):
    """Recompute balances and both interest credits so everything agrees."""
    for q in QUARTERS:
        tag = f"INT/QUARTER {MON[q[0][1]]}-{MON[q[-1][1]]}"
        for r in rows:
            if r["text"] == tag:
                r["credit"] = 0
        running(rows, opening)
        amt = quarter_interest(rows, opening, q)
        for r in rows:
            if r["text"] == tag:
                r["credit"] = amt
        running(rows, opening)
    return rows


def ref(channel, day, serial):
    return f"{CHANNEL[channel]}{day[2:4]}{day[5:7]}{day[8:10]}{serial:05d}"


def make_case(seed):
    g = Rng(seed * 7919 + 17)
    name = g.pick(FIRST) + " " + g.pick(LAST)
    employer = g.pick(EMPLOYER)
    gross0 = g.int(300, 1050) * 10000
    years = g.int(0, 14)
    spend = 0.75 + 0.5 * g.mid()  # how freely this person spends
    rents = g.chance(0.78)
    rent = int(gross0 * (0.18 + 0.12 * g.next()) / 50000 + 0.5) * 50000 if rents else 0
    landlord = g.pick(LAST).upper()
    has_emi = g.chance(0.35)
    emi = int(gross0 * (0.07 + 0.1 * g.next()) / 100 + 0.5) * 100 if has_emi else 0
    lender = g.pick(LENDER)
    sip = g.pick([100000, 200000, 300000, 500000]) if g.chance(0.3) else 0
    home = int(gross0 * (0.08 + 0.34 * g.mid()) / 50000 + 0.5) * 50000 if g.chance(0.8) else 0
    phone = g.pick([23900, 29900, 39900, 59900])
    shops = [g.pick(SHOP), g.pick(SHOP)]
    side = int(gross0 * (0.06 + 0.2 * g.next()) / 100) * 100 if g.chance(0.12) else 0  # genuine side income
    client = g.pick(["TUITION GROUP", "WEEKEND DESIGN", "HOME BAKERY"])
    paise_habit = 0.25 + 0.5 * g.next()

    raw = []  # (date, order, channel, text, debit, credit)

    def add(y, m, d, ch, text, debit=0, credit=0):
        raw.append([iso(y, m, d), g.int(100, 99999), ch, ch + "/" + text, debit, credit])

    def upi(lo, hi):
        amt = g.int(lo, hi) * 100
        return amt + g.int(1, 99) if g.chance(paise_habit) else amt

    slips = []
    for y, m in MONTHS:
        end = last_day(y, m)
        gross = gross0
        if g.chance(0.25):
            gross = int(gross0 * (0.96 + 0.09 * g.next()) / 10000 + 0.5) * 10000
        s = make_slip(gross)
        s["month"] = f"{y}-{m:02d}"
        slips.append(s)
        sd = salary_day(y, m)
        raw.append([iso(y, m, sd), 90000 + g.int(0, 9000), "NEFT", f"NEFT/SALARY {employer.upper()} {MON[m]}", 0, s["net"]])
        if rents:
            add(y, m, g.int(2, 6), "UPI", f"RENT {landlord}", debit=rent)
        if home:
            add(y, m, g.int(1, 5), "UPI", "TO HOME FAMILY", debit=home)
        if has_emi:
            if g.chance(0.05):  # bounced once, paid a few days later with a fee
                add(y, m, 7, "CHG", "EMI RETURN FEE", debit=50000)
                add(y, m, g.int(9, 13), "ACH", f"EMI {lender.upper()}", debit=emi)
            else:
                add(y, m, 7, "ACH", f"EMI {lender.upper()}", debit=emi)
        if sip:
            add(y, m, 10, "ACH", "SIP INDEX FUND", debit=sip)
        add(y, m, g.int(8, 16), "UPI", "POWER BILL", debit=g.int(500, 2600) * 100 + g.int(0, 99))
        add(y, m, g.int(1, 28), "UPI", "MOBILE PLAN", debit=phone)
        for _ in range(g.int(2, 3)):
            add(y, m, g.int(1, end), "UPI", g.pick(shops), debit=upi(int(250 * spend), int(3800 * spend)))
        for _ in range(g.int(1, 2)):
            add(y, m, g.int(1, end), "UPI", g.pick(OTHER), debit=upi(120, int(gross0 / 100 * 0.07 * spend)))
        for _ in range(g.int(1, 2)):
            add(y, m, g.int(1, end), "ATM", "CASH NAGARPUR", debit=g.int(2, 5 + int(gross0 / 1500000)) * 50000)
        if g.chance(0.45):
            add(y, m, g.int(1, end), "UPI", "FROM " + g.pick(FRIEND), credit=g.int(1, 30) * 10000 + (g.int(0, 9900) if g.chance(0.5) else 0))
        if g.chance(0.10):  # genuine round help from family
            add(y, m, g.int(1, end), "UPI", "FROM FAMILY", credit=g.pick([500000, 1000000, 1500000]))
        if side:
            for _ in range(g.int(1, 2)):
                amt = int(side * (0.6 + 0.8 * g.next()) / 10000 + 0.5) * 10000
                add(y, m, g.int(1, end), "UPI", "FROM " + client, credit=amt)
        if g.chance(0.05):  # genuine money received for someone and passed on
            d0, amt, who = g.int(1, 20), g.int(4, 30) * 50000, g.pick(FRIEND)
            add(y, m, d0, "UPI", "FROM " + who, credit=amt)
            add(y, m, d0 + g.int(1, 6), "UPI", "TO " + g.pick(FRIEND), debit=amt)
        if g.chance(0.05):  # genuine loan to a friend that comes back
            d0, amt, who = g.int(1, 18), g.int(3, 12) * 100000, g.pick(FRIEND)
            add(y, m, d0, "UPI", "TO " + who, debit=amt)
            add(y, m, d0 + g.int(3, 9), "UPI", "FROM " + who, credit=amt)
    for q in QUARTERS:
        y, m = q[-1]
        raw.append([iso(y, m, last_day(y, m)), 99999, "INT", f"INT/QUARTER {MON[q[0][1]]}-{MON[m]}", 0, 0])
    raw.sort(key=lambda r: (r[0], r[1]))
    rows = [{"date": r[0], "ref": ref(r[2], r[0], r[1]), "text": r[3], "debit": r[4], "credit": r[5], "balance": 0} for r in raw]
    for a, b in zip(rows, rows[1:]):  # two serials on one day must differ
        if a["date"] == b["date"] and int(b["ref"][7:]) <= int(a["ref"][7:]):
            b["ref"] = b["ref"][:7] + f"{min(int(a['ref'][7:]) + 1, 99999):05d}"
    x = g.int(0, 1000)  # some people live from pay to pay, others have savings
    opening = gross0 * (100 + 6 * x * x // 1000) // 1000 // 100 * 100 + g.int(0, 9999)
    settle(rows, opening)
    low = min(r["balance"] for r in rows)
    if low < 50000:  # nobody here is overdrawn unless a check needs it
        opening += (50000 - low) // 100 * 100 + g.int(0, 90) * 10000
        settle(rows, opening)
    renumber(rows)

    want = 0.10 + 0.38 * g.next()
    months = g.pick(TENURE)
    per = instalment(10000000, months)
    principal = max(2, min(80, int(gross0 * want / per * 10 + 0.5))) * 1000000
    net = [s["net"] for s in slips]
    declared = 0 if emi and g.chance(0.15) else emi  # some people forget to mention a loan
    return {
        "id": f"NDB-{seed:05d}",
        "seed": seed,
        "form": {
            "name": name,
            "employer": employer,
            "years": years,
            "income": sum(net[3:]) // 3 // 100 * 100,
            "emis": declared,
            "amount": principal,
            "months": months,
            "purpose": g.pick(PURPOSE),
        },
        "statement": {"bank": BANK, "holder": name, "from": "2026-04-01", "to": "2026-09-30", **header(rows, opening), "rows": rows},
        "slips": slips[3:],
    }
