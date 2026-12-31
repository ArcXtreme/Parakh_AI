"""Read a bank statement or payslip from a PDF or CSV, and look for signs of editing.

Reading and checking work on plain words with a position: which page, where on
the line, which font and size. web/intake.js does the same in the browser, and
a test checks that both read a file the same way. Files are read in memory and
never saved. Scans (pictures of paper) are not supported yet.
"""
import csv
import io
import re

from .checks import finding, rs

EDITORS = ["ilovepdf", "sejda", "smallpdf", "pdfescape", "photoshop", "illustrator", "canva", "foxit", "pdf-xchange", "nitro", "inkscape", "libreoffice draw",
           "pdffiller", "wondershare", "pdfelement", "master pdf", "soda pdf", "pdf24", "dochub", "coreldraw", "acrobat pro", "pdf editor"]
MONTH = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
AMOUNT = re.compile(r"^[₹]?-?\d[\d,]*\.\d\d(?:cr|dr)?$", re.I)
HEADS = [("date", ["date"]), ("text", ["particulars", "narration", "description", "details", "remarks"]), ("ref", ["ref", "reference", "chq", "cheque"]),
         ("debit", ["debit", "debits", "withdrawal", "withdrawals", "dr"]), ("credit", ["credit", "credits", "deposit", "deposits", "cr"]),
         ("amount", ["amount"]), ("balance", ["balance"])]


class CannotRead(ValueError):
    """The message is shown to the person."""


# ---- words with positions ----
def pdf_words(data, password=""):
    import pdfplumber
    from pdfplumber.utils.exceptions import PdfminerException
    try:
        pdf = pdfplumber.open(io.BytesIO(data), password=password or "")
    except PdfminerException as e:
        if "Password" in repr(e):
            raise CannotRead("This PDF has a password. Type it in and try again.") from None
        raise CannotRead("This file isn't a PDF that can be opened.") from None
    words, sizes = [], []
    with pdf:
        if len(pdf.pages) > 60:
            raise CannotRead("This PDF has more than 60 pages. Send a shorter period.")
        for p, page in enumerate(pdf.pages):
            sizes.append([float(page.width), float(page.height)])
            w = None
            for c in page.chars:
                y, font = float(page.height) - c["matrix"][5], c["fontname"].split("+")[-1]
                if c["text"].isspace():
                    w = None
                    continue
                if w is None or abs(w["y"] - y) > 0.3 or w["font"] != font or abs(w["size"] - c["size"]) > 0.05 or c["x0"] - w["x1"] > 0.25 * c["size"] or c["x0"] < w["x1"] - 0.5 * c["size"]:
                    w = {"p": p, "x0": c["x0"], "x1": c["x1"], "y": y, "size": round(c["size"], 2), "font": font, "text": "", "exact": True}
                    words.append(w)
                w["text"] += c["text"]
                w["x1"] = max(w["x1"], c["x1"])
    if len(words) < 20:
        raise CannotRead("This PDF is a picture, so there's no text to read. Parakh can't read scans yet.")
    return number(words), sizes


def pdf_meta(data, password=""):
    from pypdf import PdfReader
    out = {"producer": "", "creator": "", "created": "", "modified": "", "saves": max(1, data.count(b"%%EOF")), "linear": b"/Linearized" in data[:2048]}
    try:
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            r.decrypt(password or "")
        m = r.metadata or {}
        out["producer"], out["creator"] = str(m.get("/Producer") or ""), str(m.get("/Creator") or "")
        out["created"], out["modified"] = str(m.get("/CreationDate") or ""), str(m.get("/ModDate") or "")
    except Exception:  # damaged details are not a reason to stop reading
        pass
    return out


# ---- small readers ----
def paise(t):
    t = t.lower().replace("₹", "").replace(",", "")
    sign = -1 if t.startswith("-") or t.endswith("dr") else 1
    t = t.strip("-").removesuffix("cr").removesuffix("dr")
    a, b = t.split(".")
    return sign * (int(a) * 100 + int(b))


def read_date(words):
    """A date from the first words of a line. Returns (date, how many words it took)."""
    for k in (1, 2, 3):
        if len(words) < k:
            break
        t = " ".join(words[:k]).strip(",")
        m = re.match(r"^(\d{4})-(\d\d)-(\d\d)$", t)
        if m:
            y, mo, d = map(int, m.groups())
        else:
            m = re.match(r"^(\d\d?)[/.-](\d\d?)[/.-](\d{4}|\d\d)$", t)
            if m:
                d, mo, y = map(int, m.groups())
            else:
                m = re.match(r"^(\d\d?)[ /-]?([A-Za-z]{3})[a-z]*[ ,/-]*(\d{4}|\d\d)$", t)
                if not m or m.group(2).lower() not in MONTH:
                    continue
                d, mo, y = int(m.group(1)), MONTH[m.group(2).lower()], int(m.group(3))
        y += 2000 if y < 100 else 0
        if 1 <= mo <= 12 and 1 <= d <= 31 and 1990 <= y <= 2100:
            return f"{y}-{mo:02d}-{d:02d}", k
    return None, 0


def number(words):
    """Remember the order the words were drawn in."""
    for i, w in enumerate(words):
        w["i"] = i
    return words


def lines_of(words):
    """Words grouped into printed lines."""
    out = []
    for w in sorted(words, key=lambda w: (w["p"], w["y"], w["x0"], w["i"])):
        if out and out[-1][0]["p"] == w["p"] and w["y"] - out[-1][0]["y"] <= 3:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(ln, key=lambda w: (w["x0"], w["i"])) for ln in out]


def join(line):
    """The line as text, with two spaces wherever there is a wide gap."""
    out = ""
    for a, b in zip([None] + line[:-1], line):
        out += ("" if a is None else "  " if b["x0"] - a["x1"] > 1.5 * b["size"] else " ") + b["text"]
    return out


def visible(words):
    """Leave out any amount that a later one was drawn on top of."""
    nums = [w for w in words if AMOUNT.match(w["text"])]
    gone = set()
    for i, w in enumerate(nums):
        for v in nums[i + 1:]:
            if v["p"] == w["p"] and abs(v["y"] - w["y"]) <= 0.5 * min(v["size"], w["size"]) and min(v["x1"], w["x1"]) - max(v["x0"], w["x0"]) > 0.3 * min(v["x1"] - v["x0"], w["x1"] - w["x0"]):
                gone.add(w["i"] if w["i"] < v["i"] else v["i"])
    return [w for w in words if w["i"] not in gone]


def heads_of(line):
    """Column positions if this line is the table's heading."""
    cols, low = {}, [re.sub(r"[^a-z ]", " ", w["text"].lower()).split() for w in line]
    for w, parts in zip(line, low):
        for key, names in HEADS:
            if key not in cols and any(t in names for t in parts):
                cols[key] = {"x0": w["x0"], "x1": w["x1"]}
                break
    ok = "date" in cols and "balance" in cols and (("debit" in cols and "credit" in cols) or "amount" in cols)
    return cols if ok else None


def summary_label(t):
    t = t.lower()
    if "opening" in t or "brought forward" in t or "b/f" in t:
        return "opening"
    if "closing" in t or "carried forward" in t:
        return "closing"
    if ("total" in t or "money" in t) and re.search(r"debit|withdrawal|out\b", t):
        return "debits"
    if ("total" in t or "money" in t) and re.search(r"credit|deposit|in\b", t):
        return "credits"
    return None


def read_statement(words):
    """Rows, summary and the words behind each amount."""
    lines, cols, rows, head = lines_of(visible(words)), None, [], {}
    names = {}
    for ln in lines:
        found = heads_of(ln)
        if found:
            cols = found
            continue
        texts = [w["text"] for w in ln]
        joined = join(ln)
        if cols is None:
            for part in joined.split("  "):
                m = re.match(r"^(?:account holder|account name|customer name|name)\s*:?\s+(.+)$", part, re.I)
                if m:
                    names.setdefault("holder", m.group(1))
                elif re.match(r"^[A-Z][A-Za-z&. ]*\b(?:Bank|BANK)\b[A-Za-z&. ]*$", part):
                    names.setdefault("bank", part)
        amounts = [w for w in ln if AMOUNT.match(w["text"])]
        day, used = read_date(texts) if cols else (None, 0)
        if cols is None or not day:
            # summary lines: a label, then its amount, maybe several on one line
            label = ""
            hit = False
            for w in ln:
                if AMOUNT.match(w["text"]):
                    k = summary_label(label)
                    if k:
                        head[k] = {"value": paise(w["text"]), "word": w}
                        hit = True
                    label = ""
                else:
                    label += " " + w["text"]
            if not hit and cols and rows and not amounts and "text" in cols and ln[0]["x0"] >= cols["text"]["x0"] - 6 and ln[0]["p"] == rows[-1]["p"] and ln[0]["y"] - rows[-1]["y"] <= 14:
                rows[-1]["text"] += " " + " ".join(texts)
            continue
        cells = {}
        for w in amounts:
            best = min((k for k in ("debit", "credit", "amount", "balance") if k in cols),
                       key=lambda k: min(abs(w["x1"] - cols[k]["x1"]), abs(w["x0"] - cols[k]["x0"]), abs(w["x0"] + w["x1"] - cols[k]["x0"] - cols[k]["x1"]) / 2))
            if best not in cells or w["i"] > cells[best]["i"]:  # the last one drawn is the one you see
                cells[best] = w
        rest = [w for w in ln[used:] if w not in amounts and w["text"].lower() not in ("-", "--", "cr", "dr")]
        side = next((w["text"].lower() for w in ln if w["text"].lower() in ("cr", "dr")), "")
        refs = [w for w in rest if "ref" in cols and "text" in cols and abs(w["x0"] - cols["ref"]["x0"]) < abs(w["x0"] - cols["text"]["x0"]) and re.search(r"\d", w["text"]) and w["x0"] >= cols["ref"]["x0"] - 12]
        text = " ".join(w["text"] for w in rest if w not in refs)
        k = summary_label(text)
        if "balance" not in cells:
            continue
        balance = paise(cells["balance"]["text"])
        if k in ("opening", "closing") and not ({"debit", "credit", "amount"} & set(cells)):
            head[k] = {"value": balance, "word": cells["balance"]}
            continue
        debit = abs(paise(cells["debit"]["text"])) if "debit" in cells else 0
        credit = abs(paise(cells["credit"]["text"])) if "credit" in cells else 0
        if "amount" in cells:
            v, t = paise(cells["amount"]["text"]), cells["amount"]["text"].lower()
            down = v < 0 or side == "dr" or t.endswith("dr")
            debit, credit = (abs(v), 0) if down else (0, abs(v))
        rows.append({"n": 0, "date": day, "ref": refs[0]["text"] if refs else "", "text": text, "debit": debit, "credit": credit, "balance": balance,
                     "cells": cells, "p": ln[0]["p"], "y": ln[0]["y"], "day_word": ln[0]})
    if len(rows) < 3:
        raise CannotRead("No statement table was found. It needs columns for date, balance, and money in and out.")
    if rows[0]["date"] > rows[-1]["date"]:
        rows.reverse()
    for i, r in enumerate(rows):
        r["n"] = i + 1
    first = rows[0]
    st = {"bank": names.get("bank", "Unknown bank"), "holder": names.get("holder", ""), "from": rows[0]["date"][:8] + "01", "to": rows[-1]["date"],
          "opening": head["opening"]["value"] if "opening" in head else first["balance"] - first["credit"] + first["debit"],
          "closing": head["closing"]["value"] if "closing" in head else None,
          "debits": head["debits"]["value"] if "debits" in head else None, "credits": head["credits"]["value"] if "credits" in head else None,
          "rows": [{k: r[k] for k in ("n", "date", "ref", "text", "debit", "credit", "balance")} for r in rows]}
    return st, rows, head


def read_payslips(words):
    """One payslip per page."""
    want = [("gross", r"gross"), ("basic", r"basic"), ("pf", r"provident|\bpf\b"), ("pt", r"professional tax"), ("tds", r"income tax|\btds\b"), ("net", r"net (?:pay|salary)|take.?home")]
    out = []
    for p in sorted({w["p"] for w in words}):
        s, extra = {"gross": None, "basic": None, "pf": 0, "pt": 0, "tds": 0, "net": None, "month": None}, {"employer": "", "name": ""}
        for ln in lines_of(visible([w for w in words if w["p"] == p])):
            t = " ".join(w["text"] for w in ln)
            m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[ ,-]+(\d{4})", t, re.I)
            if m and not s["month"]:
                s["month"] = f"{m.group(2)}-{MONTH[m.group(1).lower()]:02d}"
            for key, pat in (("employer", r"^(?:employer|company)\s*:?\s+(.+)$"), ("name", r"^(?:employee|name)\s*(?:name)?\s*:?\s+(.+)$")):
                m = re.match(pat, t, re.I)
                if m and not extra[key]:
                    extra[key] = m.group(1).strip()
            amounts = [w for w in ln if AMOUNT.match(w["text"])]
            if amounts:
                label = " ".join(w["text"] for w in ln if w not in amounts).lower()
                for key, pat in want:
                    if re.search(pat, label) and not s[key]:
                        s[key] = abs(paise(max(amounts, key=lambda w: w["i"])["text"]))
                        break
        if s["net"] and s["month"]:
            out.append({**s, **extra})
    if not out:
        raise CannotRead("No payslip was found. It needs a month and a line for net pay.")
    return sorted(out, key=lambda s: s["month"])


# ---- signs of editing ----
def box(w):
    return {"p": w["p"], "x0": round(w["x0"], 1), "x1": round(w["x1"], 1), "y0": round(w["y"] - w["size"] * 0.85, 1), "y1": round(w["y"] + w["size"] * 0.25, 1)}


def when(t):
    """A PDF time like D:20260930104500+05'30' as minutes, or None."""
    m = re.match(r"D?:?(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)", t)
    if not m:
        return None
    y, mo, d, h, mi = map(int, m.groups())
    z = re.search(r"([+-])(\d\d)'?(\d\d)", t[14:])
    shift = (1 if z.group(1) == "+" else -1) * (int(z.group(2)) * 60 + int(z.group(3))) if z else 0
    return ((y * 372 + mo * 31 + d) * 24 + h) * 60 + mi - shift


HEAD_NAME = {"opening": "Opening balance", "credits": "Total credits", "debits": "Total debits", "closing": "Closing balance"}


def edit_signs(words, meta, rows=None, what="statement", head=None):
    """Findings about the file itself, each with boxes to draw on the page."""
    out = []
    by_word = {}
    for r in rows or []:
        for k, w in r["cells"].items():
            by_word[w["i"]] = (r, k)

    top = {h["word"]["i"]: HEAD_NAME[k] for k, h in (head or {}).items()}

    # 1. a number hidden under another number
    nums, hidden = [w for w in words if AMOUNT.match(w["text"])], []
    for a, w in enumerate(nums):
        for v in nums[a + 1:]:
            if v["p"] != w["p"] or abs(v["y"] - w["y"]) > 0.5 * min(v["size"], w["size"]):
                continue
            over = min(v["x1"], w["x1"]) - max(v["x0"], w["x0"])
            if over > 0.3 * min(v["x1"] - v["x0"], w["x1"] - w["x0"]) and v["text"] != w["text"]:
                hidden.append((w, v) if w["i"] < v["i"] else (v, w))
    main = [(o, n) for o, n in hidden if n["i"] in by_word and by_word[n["i"]][1] != "balance"]
    for old, new in main or hidden[:1]:
        r = by_word.get(new["i"], (None, ""))[0]
        name = f"Row {r['n']}: " if r else top[new["i"]] + ": " if new["i"] in top else ""
        out.append({**finding("pdf", "tamper", name + "another number is hidden under this one",
                              f"The {what} shows {rs(paise(new['text']))}. Under it, the file still holds {rs(paise(old['text']))}.", [r["n"]] if r else [],
                              {"shown": paise(new["text"]), "expected": paise(old["text"]), **({"row": r["n"], "field": by_word[new["i"]][1]} if r else {})}), "boxes": [box(new)]})
    rest = [h for h in hidden if h not in (main or hidden[:1])]
    if rest:
        ns = sorted({by_word[n["i"]][0]["n"] for _, n in rest if n["i"] in by_word})
        out.append({**finding("pdf", "tamper", f"{len(rest)} more figure{'s' if len(rest) > 1 else ''} cover{'' if len(rest) > 1 else 's'} an older number",
                              "The balances or totals were redone to fit. The old ones are still in the file.", ns,
                              {"count": len(rest), "older": [paise(o["text"]) for o, _ in rest]}), "boxes": [box(n) for _, n in rest]})
    done = {(by_word[n["i"]][0]["n"] if n["i"] in by_word else None, paise(n["text"])) for _, n in hidden}

    # 2. a different font or size among the amounts
    cells = [(r, k, w) for r in rows or [] for k, w in r["cells"].items()] if rows else [(None, "", w) for w in nums]
    groups = {}
    for r, k, w in cells:
        groups.setdefault((w["font"], round(w["size"], 1)), []).append((r, k, w))
    ranked = sorted(groups.items(), key=lambda g: (-len(g[1]), g[0]))
    odd = [c for _, g in ranked[1:] for c in g] if ranked and len(ranked[0][1]) * 2 >= len(cells) else []
    odd = [c for c in odd if (c[0]["n"] if c[0] else None, paise(c[2]["text"])) not in done]
    if odd and (rows or len(odd) <= 2):
        main, other = ranked[0][0], (odd[0][2]["font"], round(odd[0][2]["size"], 1))
        ns = sorted({c[0]["n"] for c in odd if c[0]})
        where = f"Row {ns[0]}: " if len(ns) == 1 else f"{len(ns)} rows: " if ns else ""
        out.append({**finding("pdf", "tamper", where + ("this amount is" if len(odd) == 1 else "these amounts are") + " in a different font",
                              f"The other amounts use {main[0]} at {main[1]:g} points. {'This one uses' if len(odd) == 1 else 'These use'} {other[0]} at {other[1]:g}.",
                              ns, {**({"row": ns[0]} if ns else {}), "font": other[0], "count": len(odd)}), "boxes": [box(c[2]) for c in odd]})
        done |= {(c[0]["n"] if c[0] else None, paise(c[2]["text"])) for c in odd}

    # 3. an amount that sits out of line
    moved = []
    for k in ("debit", "credit", "amount", "balance"):
        col = [(r, w) for r, kk, w in cells if kk == k and w["exact"]]
        if len(col) < 8:
            continue
        for edge in ("x1", "x0"):
            mid = sorted(w[edge] for _, w in col)[len(col) // 2]
            off = [(r, w) for r, w in col if abs(w[edge] - mid) > 0.8]
            if len(off) <= len(col) * 0.15:
                moved += off
                break
    drop = sorted(w["y"] - r["day_word"]["y"] for r, _, w in cells if r)
    if drop and abs(drop[len(drop) // 2]) < 0.2:
        moved += [(r, w) for r, _, w in cells if r and abs(w["y"] - r["day_word"]["y"]) > 0.6]
    seen, left = set(), []
    for r, w in moved:
        if w["i"] not in seen and (r["n"], paise(w["text"])) not in done:
            seen.add(w["i"])
            left.append((r, w))
    if left:
        ns = sorted({r["n"] for r, _ in left})
        out.append({**finding("pdf", "tamper", (f"Row {ns[0]}: this amount sits" if len(ns) == 1 else f"{len(ns)} rows: amounts sit") + " out of line",
                              "A bank's software prints every amount in a column at the same edge. " + ("This one has moved." if len(left) == 1 else "These have moved."),
                              ns, {"row": ns[0], "count": len(left)}), "boxes": [box(w) for _, w in left]})

    # 4. the file's own history
    said = []
    tool = next((e for e in EDITORS if e in (meta["producer"] + " " + meta["creator"]).lower()), None)
    if tool:
        said.append(f"It was last saved by {(meta['producer'] or meta['creator'])[:60]}, which can edit PDFs")
    a, b = when(meta["created"]), when(meta["modified"])
    if a and b and b - a > 60:
        n = b - a
        gap = f"{n // 1440} day{'s' if n // 1440 != 1 else ''}" if n >= 1440 else f"{n // 60} hour{'s' if n // 60 != 1 else ''}"
        said.append(f"It was changed {gap} after it was made")
    if meta["saves"] > (2 if meta["linear"] else 1):
        said.append(f"It was saved {meta['saves']} times")
    if said:
        out.append({**finding("pdf", "concern", f"This {what} was changed after it was made", ". ".join(said) + ". That can be harmless, so weigh it with the rest.", [],
                              {"tool": tool or "", "saves": meta["saves"]}), "boxes": []})
    return out


# ---- a whole file ----
def fingerprint(signs, meta):
    """How a file was edited, so the same handiwork can be recognised later."""
    fonts = sorted({f["facts"]["font"] for f in signs if f["facts"].get("font")})
    tool = next((f["facts"]["tool"] for f in signs if f["facts"].get("tool")), "")
    hard = any(f["kind"] == "tamper" for f in signs)
    return "|".join([tool, *fonts]) if hard and (tool or fonts) else ""


def from_pdf(data, password=""):
    words, sizes = pdf_words(data, password)
    meta = pdf_meta(data, password)
    st, rows, head = read_statement(words)
    signs = edit_signs(words, meta, rows, head=head)
    docs = build(st, signs, meta, sizes)
    docs["pdf"]["places"] = [box(next(r["cells"][k] for k in ("credit", "debit", "amount", "balance") if k in r["cells"])) for r in rows]
    return docs


def build(st, signs, meta, sizes):
    ours = st["bank"].lower().startswith("nagarpur demo bank")
    return {"id": "Upload", "kind": "invented" if ours else "upload", "form": {}, "slips": [], "statement": st,
            "pdf": {"signs": signs, "meta": meta, "pages": sizes, "mark": fingerprint(signs, meta)}}


def add_payslips(docs, data, password=""):
    words, _ = pdf_words(data, password)
    meta = pdf_meta(data, password)
    docs["slips"] = read_payslips(words)
    docs.setdefault("pdf", {"signs": [], "meta": meta, "pages": [], "mark": ""})
    docs["pdf"]["slip_signs"] = edit_signs(words, meta, None, "payslip")
    return docs


def from_csv(text):
    """A CSV with a heading row. Columns can be in any order."""
    grid = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    words, y = [], 0.0
    for r in grid:
        y += 10
        for i, c in enumerate(r):
            c = c.strip()
            if re.fullmatch(r"[₹]?-?\d[\d,]*(\.\d)?", c) and i > 0 and len(r) > 3:
                c = c + ".00" if "." not in c else c + "0"
            for k, part in enumerate(c.split()):
                words.append({"p": 0, "x0": i * 200.0 + k, "x1": i * 200.0 + k + 0.5, "y": y, "size": 8.0, "font": "csv", "text": part, "exact": False})
    st, _, _ = read_statement(number(words))
    return build(st, [], {"producer": "", "creator": "", "created": "", "modified": "", "saves": 1, "linear": False}, [])
