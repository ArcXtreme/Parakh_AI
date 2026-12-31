"""Two deeper looks the agent takes only when a file gives it a reason to.

rebuild      something was changed: put the likely original figures back and
             see what the change was hiding
rows_behind  every sum agrees but the pattern is odd: find the rows to ask about
"""
import copy

from .checks import salary_rows
from .real import is_interest, ordinal
from .risk import afford


def rebuild(docs, ev):
    """Uses the best source for each row: a hidden number, then the balances, then the payslip."""
    rank = {"pdf": 0, "balance": 1, "payslips": 2}
    clues = sorted((e for e in ev.values() if e["kind"] == "tamper" and e["check"] in rank and e["data"].get("row") and e["data"].get("expected") is not None),
                   key=lambda e: (rank[e["check"]], e["data"]["row"]))
    new, fixed = copy.deepcopy(docs), []
    rows = new["statement"]["rows"]
    done = set()
    for e in clues:
        d = e["data"]
        r = rows[d["row"] - 1]
        side = "credit" if r["credit"] else "debit"
        if d.get("field") == "balance" or d["row"] in done or r[side] != d["shown"] or d["shown"] == d["expected"]:
            continue
        done.add(d["row"])
        r[side] = d["expected"]
        fixed.append({"row": d["row"], "shown": d["shown"], "likely": d["expected"]})
    if not fixed:
        return None
    b = new["statement"]["opening"]
    for r in rows:
        b += r["credit"] - r["debit"]
        r["balance"] = b
    out = {"rows": fixed}
    if docs.get("form", {}).get("amount"):
        a, z = afford(docs), afford(new)
        if a["pay"] and z["pay"]:
            out.update(pay_shown=a["pay"], pay_likely=z["pay"], percent_shown=a["percent"], percent_likely=z["percent"], limit=a["limit"])
    return out


def rows_behind(docs, reasons, most=4):
    """Row numbers that drive each odd-looking fact, largest first."""
    all_rows = [r for r in docs["statement"]["rows"] if not is_interest(r) and not r["text"].startswith("INT/")]
    pays = {r["n"] for r in salary_rows(docs)}
    ins = [r for r in all_rows if r["credit"] and r["n"] not in pays]
    outs = [r for r in all_rows if r["debit"]]
    got = []
    for name in reasons:
        if name in ("in_and_out", "in_out"):
            for r in ins:
                d0 = ordinal(r["date"])
                back = next((o for o in outs if o["debit"] == r["credit"] and 0 <= ordinal(o["date"]) - d0 <= 14), None)
                if back:
                    got += [r, back]
        elif name in ("repeat_rows", "repeat_var", "days_match"):
            seen = {}
            for r in outs:
                seen.setdefault((r["text"], r["debit"]), []).append(r)
            got += [r for v in sorted(seen.values(), key=lambda v: (-len(v), v[0]["n"])) if len(v) > 1 and v[0]["debit"] % 10000 for r in v[:2]]
        elif name in ("pay_change", "fixed_change"):
            pool = [r for r in all_rows if r["n"] in pays] if name == "pay_change" else [r for r in outs if "RENT" in r["text"] or "HOME FAMILY" in r["text"] or r["text"].startswith("ACH/")]
            by = {}
            for r in pool:
                by.setdefault("pay" if name == "pay_change" else r["text"], []).append(r)
            for v in by.values():
                amounts = sorted(r["credit"] or r["debit"] for r in v)
                got += [r for r in v if (r["credit"] or r["debit"]) != amounts[len(amounts) // 2]]
        elif name in ("spend_share", "cash_share", "fixed_share", "cash_out", "fixed_out", "out_count", "out_spread", "round_out"):
            got += sorted(outs, key=lambda r: (-r["debit"], r["n"]))[:2]
        else:
            got += sorted(ins, key=lambda r: (-r["credit"], r["n"]))[:3]
    out = []
    for r in got:
        if r["n"] not in out:
            out.append(r["n"])
    return sorted(out[:most])
