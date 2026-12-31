"""Draw sample PDFs from the invented bank, and edited copies of them.

python samples.py          writes the demo files to web/samples/
python samples.py --test   draws 960 files in four layouts and measures the edit checks

Only the invented Nagarpur Demo Bank is ever drawn. Every page is marked SAMPLE.
"""
import base64
import copy
import io
import json
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from parakh.bank import MON, make_case
from parakh.challenger import repair
from parakh.checks import run_checks
from parakh.intake import CannotRead, add_payslips, from_pdf
from parakh.risk import afford
from parakh.rng import Rng

HERE = Path(__file__).parent
A4 = (595.28, 841.89)
LAYOUTS = [
    {"font": "Helvetica", "size": 8.5, "date": "{d}/{m}/{y}", "cols": [("Date", 40, 0), ("Particulars", 100, 0), ("Reference", 290, 0), ("Debit", 420, 1), ("Credit", 485, 1), ("Balance", 555, 1)]},
    {"font": "Times-Roman", "size": 9, "date": "{d}-{b}-{y}", "cols": [("Txn Date", 36, 0), ("Description", 105, 0), ("Withdrawals", 400, 1), ("Deposits", 475, 1), ("Balance", 560, 1)]},
    {"font": "Courier", "size": 7.5, "date": "{y}-{m}-{d}", "cols": [("Date", 34, 0), ("Narration", 95, 0), ("Chq/Ref", 285, 0), ("Withdrawal", 425, 1), ("Deposit", 490, 1), ("Balance", 562, 1)]},
    {"font": "Helvetica", "size": 8, "date": "{d} {b} {y}", "cols": [("Date", 40, 0), ("Details", 110, 0), ("Amount", 450, 1), ("Balance", 555, 1)], "drcr": True},
]


def money(p):
    r, c = divmod(abs(p), 100)
    s = str(r)
    if len(s) > 3:
        h, t = s[:-3], s[-3:]
        bits = []
        while len(h) > 2:
            bits.insert(0, h[-2:])
            h = h[:-2]
        s = ",".join(([h] if h else []) + bits + [t])
    return ("-" if p < 0 else "") + f"{s}.{c:02d}"


def day(iso, how):
    y, m, d = iso.split("-")
    return how.format(y=y, m=m, d=d, b=MON[int(m)].title())


def stamp(c, producer, creator="Nagarpur Demo Bank core system"):
    c.setProducer(producer)
    c.setCreator(creator)


def draw_statement(docs, layout=0, edits=None, producer="DemoBank Print Server 4.2"):
    """edits: {(row, field): how}. how = {font, size, dx, dy, old} draws that amount the way an editor would."""
    L, st, edits = LAYOUTS[layout], docs["statement"], edits or {}
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    stamp(c, producer)
    H = A4[1]

    def put(x, y, t, right=0, font=None, size=None):
        c.setFont(font or L["font"], size or L["size"])
        (c.drawRightString if right else c.drawString)(x, H - y, t)

    def amount(x, y, text, key):
        e = edits.get(key)
        if not e:
            return put(x, y, text, 1)
        if e.get("old"):
            put(x, y, e["old"], 1)
            c.setFillGray(1)
            w = c.stringWidth(e["old"], L["font"], L["size"]) + 4
            c.rect(x - w, H - y - 2, w + 2, L["size"] + 2, stroke=0, fill=1)
            c.setFillGray(0)
        put(x + e.get("dx", 0), y + e.get("dy", 0), text, 1, e.get("font"), e.get("size"))

    def heading():
        c.setFillGray(0.86)
        c.setFont("Helvetica", 9)
        c.drawString(40, H - 24, "SAMPLE - invented bank, invented customer")
        c.setFillGray(0)
        return 40
    y = heading()
    put(40, y + 12, "Nagarpur Demo Bank", size=15)
    put(40, y + 32, "Statement of account")
    put(40, y + 48, f"Account holder: {st['holder']}")
    put(40, y + 62, f"Period: {day(st['from'], L['date'])} to {day(st['to'], L['date'])}")
    for i, (k, t) in enumerate((("opening", "Opening balance"), ("credits", "Total credits"), ("debits", "Total debits"), ("closing", "Closing balance"))):
        put(330, y + 20 + i * 14, t)
        amount(555, y + 20 + i * 14, money(st[k]), ("head", k))
    y += 92

    def titles(y):
        for name, x, right in L["cols"]:
            put(x, y, name, right, "Times-Bold" if L["font"].startswith("Times") else L["font"].split("-")[0] + "-Bold")
        return y + 15
    y = titles(y)
    for r in st["rows"]:
        if y > H - 50:
            c.showPage()
            y = titles(heading() + 14)
        for name, x, right in L["cols"]:
            low = name.lower()
            if "date" in low:
                put(x, y, day(r["date"], L["date"]))
            elif low in ("particulars", "description", "narration", "details"):
                put(x, y, r["text"])
            elif "ref" in low:
                put(x, y, r["ref"])
            elif low.startswith(("debit", "withdrawal")):
                if r["debit"]:
                    amount(x, y, money(r["debit"]), (r["n"], "debit"))
            elif low.startswith(("credit", "deposit")):
                if r["credit"] or r["text"].startswith("INT"):
                    amount(x, y, money(r["credit"]), (r["n"], "credit"))
            elif low == "amount":
                side = "credit" if r["credit"] else "debit"
                amount(x, y, money(r[side]), (r["n"], side))
                put(x + 6, y, "Cr" if r["credit"] else "Dr")
            else:
                amount(x, y, money(r["balance"]), (r["n"], "balance"))
        y += 14.5
    c.save()
    return buf.getvalue()


def draw_payslips(docs):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(420, 300), invariant=1)
    stamp(c, "DemoPayroll 7", "Payroll")
    for s in docs["slips"]:
        y, m = s["month"].split("-")
        c.setFont("Helvetica", 8)
        c.setFillGray(0.86)
        c.drawString(30, 280, "SAMPLE - invented employer")
        c.setFillGray(0)
        c.setFont("Helvetica", 10)
        for i, t in enumerate((f"Employer: {docs['form']['employer']}", f"Employee: {docs['form']['name']}", f"Payslip for {['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][int(m)]} {y}")):
            c.drawString(30, 255 - i * 15, t)
        for i, (t, k) in enumerate((("Basic pay", "basic"), ("Gross pay", "gross"), ("Provident fund", "pf"), ("Professional tax", "pt"), ("Income tax", "tds"), ("Net pay", "net"))):
            c.drawString(30, 195 - i * 18, t)
            c.drawRightString(330, 195 - i * 18, money(s[k]))
        c.showPage()
    c.save()
    return buf.getvalue()


def resave(data, producer, days=None, times=0):
    """What an editing program leaves behind: its name, a later date, extra saves."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    made = "D:20261001090000+05'30'"
    w.add_metadata({"/Producer": producer, "/CreationDate": made, "/ModDate": made if days is None else f"D:202610{1 + days:02d}211500+05'30'"})
    b = io.BytesIO()
    w.write(b)
    out = b.getvalue()
    for _ in range(times):
        w = PdfWriter(io.BytesIO(out), incremental=True)
        w.add_metadata({"/ModDate": f"D:202610{1 + days:02d}213000+05'30'"})
        b = io.BytesIO()
        w.write(b)
        out = b.getvalue()
    return out


def raise_salary(docs, month, factor, level):
    """Raise one salary. Level 0 fixes nothing, 3 fixes every sum."""
    new = copy.deepcopy(docs)
    r = next(r for r in new["statement"]["rows"] if "SALARY" in r["text"] and r["date"][:7] == month)
    r["credit"] = int(r["credit"] * factor / 100000 + 0.5) * 100000
    repair(new, level)
    if level > 1:
        new["form"]["income"] = r["credit"]
    changed = {}
    for a, b in zip(docs["statement"]["rows"], new["statement"]["rows"]):
        for k in ("debit", "credit", "balance"):
            if a[k] != b[k]:
                changed[(a["n"], k)] = money(a[k])
    for k in ("credits", "closing"):
        if docs["statement"][k] != new["statement"][k]:
            changed[("head", k)] = money(docs["statement"][k])
    return new, changed


DEMO = 21  # the invented customer in the demo files
STYLES = {
    "cover": lambda old, g: {"old": old, "font": "Helvetica"},
    "font": lambda old, g: {"font": g.pick(["Helvetica-Oblique", "Times-Italic", "Courier-Bold"])},
    "size": lambda old, g: {"size": g.pick([7, 9.5, 10])},
    "moved": lambda old, g: {"dx": g.pick([-3, -2, 1.5, 2.5]), "dy": g.pick([0, 0.9, -1.1])},
    "clean": lambda old, g: {},
}


def test(n=40):
    """How well the reader reads, and how well each kind of edit is seen."""
    out = {"genuine": {"files": 0, "rows": 0, "rows_right": 0, "flagged": 0}, "edited": {k: [0, 0] for k in STYLES}, "smart_all_checks": [0, 0]}
    for lay in range(4):
        for s in range(n):
            case = make_case(60000 + lay * 500 + s)
            data = draw_statement(case, lay, producer=["DemoBank Print Server 4.2", "iText 5.5", "Apache FOP 2.6", "JasperReports"][s % 4])
            docs = from_pdf(data)
            got, want = docs["statement"]["rows"], case["statement"]["rows"]
            g = out["genuine"]
            g["files"] += 1
            g["rows"] += len(want)
            g["rows_right"] += sum(all(a[k] == b[k] for k in ("date", "text", "debit", "credit", "balance")) for a, b in zip(got, want)) if len(got) == len(want) else 0
            g["flagged"] += any(f["kind"] == "tamper" for f in run_checks({**docs, "kind": "upload"}) + docs["pdf"]["signs"])
            for i, (style, how) in enumerate(STYLES.items()):
                rng = Rng(s * 17 + i)
                new, changed = raise_salary(case, "2026-09", 1.3 + 0.4 * rng.next(), 3)
                look = how("", rng)
                edits = {k: {**look, **({"old": v} if style == "cover" else {})} for k, v in changed.items()}
                d = from_pdf(draw_statement(new, lay, edits))
                seen = any(f["kind"] == "tamper" for f in d["pdf"]["signs"])
                out["edited"][style][0] += seen
                out["edited"][style][1] += 1
                d["form"], d["slips"] = new["form"], case["slips"]
                out["smart_all_checks"][0] += seen or any(f["kind"] == "tamper" for f in run_checks(d))
                out["smart_all_checks"][1] += 1
    return out


def demo():
    """Three files for the demo: genuine, clumsy, careful."""
    folder = HERE / "web" / "samples"
    folder.mkdir(parents=True, exist_ok=True)
    case = make_case(DEMO)
    (folder / "genuine-statement.pdf").write_bytes(resave(draw_statement(case), "DemoBank Print Server 4.2"))
    (folder / "payslips.pdf").write_bytes(draw_payslips(case))
    new, changed = raise_salary(case, "2026-08", 1.45, 0)
    (folder / "clumsy-edit.pdf").write_bytes(resave(draw_statement(new, edits={k: {"font": "Helvetica"} for k in changed}), "DemoBank Print Server 4.2"))
    new, changed = raise_salary(case, "2026-09", 1.45, 3)
    edits = {k: {"old": v, "font": "Times-Roman", "size": 8.8} for k, v in changed.items()}
    (folder / "careful-edit.pdf").write_bytes(resave(draw_statement(new, edits=edits), "iLovePDF", days=9, times=2))
    # the loan is a little too big for the real salary, and the raise makes it look as if it fits
    form = {**case["form"], "months": 36, "purpose": "Home repairs"}
    form["amount"] = max(a for a in range(1000000, 200000000, 1000000) if afford({**new, "form": {**form, "amount": a}})["percent"] <= 49)
    forms = {"genuine": form, "clumsy": form, "careful": {**form, "income": new["form"]["income"]}}
    (folder / "forms.json").write_text(json.dumps(forms, ensure_ascii=False), encoding="utf-8")
    # the page reads this one file, because some hosts don't serve PDFs
    b64 = lambda name: base64.b64encode((folder / name).read_bytes()).decode()
    (folder / "samples.json").write_text(json.dumps({"genuine": b64("genuine-statement.pdf"), "clumsy": b64("clumsy-edit.pdf"), "careful": b64("careful-edit.pdf"), "payslips": b64("payslips.pdf"), "forms": forms}, ensure_ascii=False), encoding="utf-8")
    return folder


if __name__ == "__main__":
    if "--test" in sys.argv:
        r = test()
        (HERE / "data/pdf_results.json").write_text(json.dumps(r, indent=1))
        print(json.dumps(r, indent=1))
    else:
        print("written to", demo())
