"""Rule search (the retrieval part). Two rankings are fused:

  BM25            matches the words
  TF-IDF cosine   matches word pieces, so "instalment" finds "instalments"

Everything runs offline. Add your own rule book with add_rules().
"""
import json
import math
import re
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
STOP = set("a an and are as at be by can do does for from has have how if in into is it its may me must no not of on or should so that the their them then there they this to was we what when where which who will with without you your".split())

# Everyday lending words and the words the rule book uses for them.
SAME = {"emi": "instalment", "installment": "instalment", "repayment": "instalment", "salary": "pay", "wage": "pay", "income": "pay",
        "paper": "document", "gender": "sex", "forged": "editing", "fake": "editing", "edited": "editing", "altered": "editing", "tampered": "editing",
        "hallucination": "invent", "hallucinate": "invent", "log": "trail", "audit": "trail", "reject": "decline", "refuse": "decline", "refused": "decline",
        "rejected": "decline", "declined": "decline", "employee": "job", "employment": "job", "employer": "job", "mandatory": "voluntary", "compulsory": "voluntary", "binding": "voluntary",
        "hidden": "undeclared", "borrower": "applicant", "customer": "applicant", "off": "stop", "halt": "stop", "human": "person", "people": "person", "maximum": "limit", "cap": "limit"}


def words(t):
    out = []
    for w in re.findall(r"[a-z0-9]+", t.lower()):
        if w not in STOP:
            w = w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            out.append(SAME.get(w, w))
    return out


def pieces(t):
    out = []
    for w in words(t):
        p = f"_{w}_"
        out += [p[i:i + 4] for i in range(max(1, len(p) - 3))]
    return out


def count(xs):
    c = {}
    for x in xs:
        c[x] = c.get(x, 0) + 1
    return c


class Rules:
    def __init__(self, book=None):
        self.book = book or json.loads((DATA / "rules.json").read_text(encoding="utf-8"))
        self.index()

    def add_rules(self, rules):
        self.book["rules"] += rules
        self.index()

    def index(self):
        rs = self.book["rules"]
        n = len(rs)
        self.w = [count(words(r["topic"] + " " + r["topic"] + " " + r["text"])) for r in rs]
        self.len = [sum(c.values()) for c in self.w]
        self.avg = sum(self.len) / n
        df = count(t for c in self.w for t in c)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        p = [count(pieces(r["topic"] + " " + r["text"])) for r in rs]
        dp = count(t for c in p for t in c)
        self.pidf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in dp.items()}
        self.p = [self.unit(c) for c in p]

    def unit(self, c):
        v = {t: (1 + math.log(k)) * self.pidf[t] for t, k in c.items() if t in self.pidf}
        s = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / s for t, x in v.items()}

    def search(self, query, k=3, only=None):
        qs, qp = words(query), self.unit(count(pieces(query)))
        n = len(self.w)
        bm, cs = [], []
        for i in range(n):
            s = 0.0
            for t in qs:
                f = self.w[i].get(t, 0)
                if f:
                    s += self.idf[t] * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * self.len[i] / self.avg))
            bm.append(s)
            cs.append(sum(x * self.p[i].get(t, 0.0) for t, x in qp.items()))
        score = [0.0] * n
        for vals in (bm, cs):
            order = sorted(range(n), key=lambda i: (-vals[i], i))
            for rank, i in enumerate(order):
                if vals[i] > 0:
                    score[i] += 1 / (20 + rank)
        ids = [i for i in sorted(range(n), key=lambda i: (-score[i], i)) if score[i] > 0
               and (not only or self.book["rules"][i]["id"].startswith(only))]
        return [{**self.book["rules"][i], "score": score[i]} for i in ids[:k]]

    def get(self, rid):
        return next((r for r in self.book["rules"] if r["id"] == rid), None)
