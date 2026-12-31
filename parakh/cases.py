"""What earlier reviews found, and what officers decided.

A name is never stored, only a code made from it with a key that stays on this
computer, so the same name can be recognised but not read back. The papers
themselves are never stored.
"""
import hashlib
import hmac
import json
import secrets
import sqlite3
from datetime import date

from .checks import rs


def signature(ev):
    """What was found, without the numbers, so two files can be compared."""
    return sorted({f"{e['check']}:{e['kind']}" for e in ev.values() if e["kind"] in ("tamper", "concern", "pattern") and e["check"] != "cases"})


def case_facts(docs, ev, key):
    f = docs.get("form") or {}
    name = " ".join((f.get("name") or docs["statement"]["holder"] or "").lower().split())
    return {"person": hmac.new(key.encode(), name.encode(), hashlib.sha256).hexdigest()[:16] if name else "",
            "employer": f.get("employer") or "", "income": f.get("income") or 0, "mark": (docs.get("pdf") or {}).get("mark", ""), "found": signature(ev)}


def links(old, new):
    """What earlier cases say about this one. `old` is a list of stored cases."""
    out = []

    def ids(cs):
        return ", ".join(str(c["id"]) for c in cs[-3:])
    same = [c for c in old if new["person"] and c["person"] == new["person"] and c["income"] and new["income"]]
    if same and abs(same[-1]["income"] - new["income"]) > 0.03 * same[-1]["income"]:
        c = same[-1]
        out.append({"kind": "link", "title": "This name applied before with a different income",
                    "why": f"Case {c['id']} gave {rs(c['income'])} a month. This form gives {rs(new['income'])}.", "data": {"case": c["id"], "then": c["income"], "now": new["income"]}})
    marks = [c for c in old if new["mark"] and c["mark"] == new["mark"]]
    if marks:
        out.append({"kind": "link", "title": "The same editing marks were seen before",
                    "why": f"Case {ids(marks)} had the same editing program and font. It may be the same template.", "data": {"cases": [c["id"] for c in marks]}})
    firm = [c for c in old if new["employer"] and c["employer"].lower() == new["employer"].lower() and c["choice"] and c["person"] != new["person"]]
    refused = [c for c in firm if c["choice"] in ("Refer", "Decline")]
    if len(refused) >= 2:
        out.append({"kind": "link", "title": "This employer appears in earlier referred files",
                    "why": f"Officers referred or declined {len(refused)} of {len(firm)} earlier files that name this employer. Call the employer on a number you look up yourself.", "data": {"referred": len(refused), "files": len(firm)}})
    alike = [c for c in old if new["found"] and c["found"] == new["found"] and c["choice"]]
    if alike:
        count = {}
        for c in alike:
            count[c["choice"]] = count.get(c["choice"], 0) + 1
        top = sorted(count, key=lambda k: (-count[k], k))[0]
        out.append({"kind": "link", "title": "Officers have decided files like this before",
                    "why": f"With the same kinds of findings, they chose {top} in {count[top]} of {len(alike)}.", "data": {"choice": top, "times": count[top], "files": len(alike)}})
    return out


class Cases:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("create table if not exists cases (id integer primary key, day text, person text, employer text, income integer, mark text, found text, advice text, choice text, reason text)")
        self.db.execute("create table if not exists secret (key text)")
        got = self.db.execute("select key from secret").fetchone()
        self.key = got[0] if got else secrets.token_hex(16)
        if not got:
            self.db.execute("insert into secret values (?)", (self.key,))
        self.db.commit()

    def all(self):
        cols = ("id", "day", "person", "employer", "income", "mark", "found", "advice", "choice", "reason")
        return [{**dict(zip(cols, r)), "found": json.loads(r[6])} for r in self.db.execute("select * from cases order by id")]

    def look(self, docs, ev):
        return links(self.all(), case_facts(docs, ev, self.key))

    def save(self, docs, ev, advice, choice, reason=""):
        c = case_facts(docs, ev, self.key)
        cur = self.db.execute("insert into cases (day, person, employer, income, mark, found, advice, choice, reason) values (?,?,?,?,?,?,?,?,?)",
                              (date.today().isoformat(), c["person"], c["employer"], c["income"], c["mark"], json.dumps(c["found"]), advice, choice, reason))
        self.db.commit()
        return cur.lastrowid

    def clear(self):
        self.db.execute("delete from cases")
        self.db.commit()
