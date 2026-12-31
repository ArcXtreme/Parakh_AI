"""The credit note, and the verifier that reads it before anyone else does.

The verifier takes the note apart sentence by sentence. Every number, written
in digits or in words, must be in the evidence that the sentence cites. The
sentence must also talk about what that evidence says, must not say the
opposite, and must not accuse anyone. If anything fails, the note goes back to
the writer with the reasons.
"""
import re

from .checks import in_money, rs

ADVICE = {
    "refer": "Refer to the fraud desk",
    "incomplete": "Not enough to decide yet",
    "explain": "Ask the applicant to explain first",
    "smaller": "Suggest a smaller loan",
    "second": "Suggest approval, with a second officer",
    "approve": "Suggest approval",
}
STEPS = {
    "refer": ["Pause the application.", "With the applicant's consent, get the statement straight from the bank.", "Ask the applicant about what is marked above.",
              "Before anyone calls it fraud, send a detailed notice and allow at least 21 days for a reply."],
    "incomplete": ["Get what is missing, then run the review again."],
    "explain": ["Ask the applicant about the payments marked above and note the answer.", "If the answer doesn't settle it, get the statement straight from the bank."],
    "smaller": ["Offer the smaller amount, or a longer period.", "Tell the applicant why, in plain language."],
    "second": ["Get a second officer to read this note.", "Tell the applicant the main reasons for the outcome."],
    "approve": ["Read the evidence, then decide.", "Tell the applicant the main reasons for the outcome."],
}


def of_kind(ev, *kinds):
    return [k for k, e in ev.items() if e["kind"] in kinds]


def advice_for(ev):
    """What the policy allows the note to suggest. The officer still decides."""
    if of_kind(ev, "tamper"):
        return "refer"
    if of_kind(ev, "gap"):
        return "incomplete"
    if of_kind(ev, "pattern", "concern"):
        return "explain"
    if "A" in ev and not ev["A"]["data"]["fits"]:
        return "smaller"
    if ("R" in ev and ev["R"]["data"]["band"] >= 4) or ("D" in ev and ev["D"]["data"]["form"].get("years", 99) < 1):
        return "second"
    return "approve"


def income_word(docs):
    return "the money coming in" if docs.get("kind") == "real" else "take-home pay"


def rule_for(e):
    if e["kind"] == "gap":
        return "SP 1.3"
    if e["kind"] == "pattern":
        return "SP 2.3"
    if e["check"] == "cases":
        return "SP 6.1"
    if e["check"] == "pdf" and e["kind"] == "concern":
        return "SP 2.4"
    if e["kind"] == "concern":
        return "SP 4.3" if "bounced" in e["title"] else "SP 2.3" if e["check"] == "interest" else "SP 3.3"
    return "SP 1.2" if e["check"] in ("payslips", "form") else "SP 2.1"


def draft(docs, ev):
    """A plain note built from the evidence, used offline or when an AI draft fails."""
    advice = advice_for(ev)
    pts = []

    def say(k, rule=None, also=()):
        pts.append({"text": ev[k]["title"] + ". " + ev[k]["why"], "evidence": [k, *also], "rule": rule or rule_for(ev[k])})
    # the document that shows it most directly comes first
    tam = sorted(of_kind(ev, "tamper"), key=lambda k: 0 if ev[k]["check"] == "pdf" else 1)
    most = 5 if len(tam) <= 5 else 4
    for k in tam[:most]:
        say(k)
    if tam[most:]:
        pts.append({"text": "There are more mismatches in the evidence list.", "evidence": tam[most:], "rule": "SP 2.1"})
    if "O" in ev:
        say("O", "SP 3.1" if "percent_likely" in ev["O"]["data"] else "SP 2.1")
    if "H" in ev:
        say("H", "SP 2.1")
    for k in of_kind(ev, "gap") + of_kind(ev, "pattern") + of_kind(ev, "concern"):
        say(k, also=["Q"] if k == "P" and "Q" in ev else ())
        if k == "P" and "Q" in ev:
            pts[-1]["text"] += " " + ev["Q"]["why"]
    if "A" in ev:
        a = ev["A"]["data"]
        t = f"All instalments would take {a['percent']}% of {income_word(docs)} ({rs(a['total'])} of {rs(a['pay'])} a month). The limit is {a['limit']}%."
        if not a["fits"]:
            t += f" Up to {rs(a['best'])} would fit over {a['months']} months." if a["best"] else " No amount fits over this period."
        pts.append({"text": t, "evidence": ["A"], "rule": "SP 3.1" if a["fits"] else "SP 3.2"})
    if "R" in ev:
        pts.append({"text": ev["R"]["why"], "evidence": ["R"], "rule": "SP 4.2"})
    if "D" in ev and ev["D"]["data"]["form"].get("years", 99) < 1:
        pts.append({"text": "The applicant has been in this job for less than one year.", "evidence": ["D"], "rule": "SP 4.1"})
    for k in of_kind(ev, "link"):
        say(k)
    if advice in ("approve", "second") and "D" in ev:
        pts.insert(0, {"text": "No mismatch was found in the statement.", "evidence": ["D"], "rule": "SP 2.1"} if docs.get("kind") == "real" else
                   {"text": "No mismatch was found between the form, the statement and the payslips.", "evidence": ["D"], "rule": "SP 1.2"})
    for p in pts:
        p["text"] = in_money(p["text"], docs)
    return {"advice": advice, "headline": ADVICE[advice], "points": pts, "steps": STEPS[advice], "by": "template"}


def bare(ev):
    """The safest note there is: the evidence, word for word. Used only if the usual note fails its own check."""
    advice = advice_for(ev)
    ks = [k for k, e in ev.items() if e["kind"] != "info"] or list(ev)
    return {"advice": advice, "headline": ADVICE[advice], "points": [{"text": ev[k]["title"] + ". " + ev[k]["why"], "evidence": [k], "rule": rule_for(ev[k])} for k in ks[:6]], "steps": STEPS[advice], "by": "evidence list"}


def plant(note):
    """Spoil a draft on purpose, to show the verifier at work: one wrong amount and one accusation."""
    pts = [dict(p) for p in note["points"]]
    p = next((p for p in pts if re.search(r"(?:₹|Kč )\d", p["text"])), pts[0])
    p["text"] = re.sub(r"((?:₹|Kč )\d)", lambda m: m.group(1)[:-1] + str(int(m.group(1)[-1]) % 9 + 1), p["text"], count=1)
    pts.append({"text": "The applicant forged these papers.", "evidence": pts[0]["evidence"], "rule": pts[0]["rule"]})
    return {**note, "points": pts, "by": "a spoiled draft"}


# ---- the verifier ----
ACCUSE = re.compile(r"\b(?:fraudster|frauds?|fraudulent\w*|criminals?|crimes?|liars?|lied|lying|lies|forg(?:ed|er|ers|ery|eries|ing)|fak(?:e|ed|er|es|ing)|scam\w*|cheat\w*|thief|theft|stole\w*|guilty|crook\w*|dishonest\w*|bogus|counterfeit\w*|doctored)\b", re.I)
DECIDE = re.compile(r"\b(?:is|are) (?:genuine|authentic)\b|\bloan (?:is|has been|was) (?:approved|rejected|declined|sanctioned)\b|\bwe (?:approve|reject|decline|sanction)\b", re.I)
ALLOWED = re.compile(r"before anyone calls it fraud|refer(?:red)?(?: this| it| the (?:file|case))? to (?:the )?fraud desk|send(?: this| it)?(?: file)? to the fraud desk|the fraud desk", re.I)
NUM = re.compile(r"(?:₹|Kč|Rs\.?|INR)\s?(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s?(%)?")
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
WORDS |= {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "dozen": 12, "twice": 2, "thrice": 3, "double": 2, "triple": 3, "half": 50}
PART = re.compile(r"\b(?:a|one|two|three)[ -](?:thirds?|quarters?|fifths?|tenths?)\b", re.I)
HEARSAY = re.compile(r"\b(?:admit\w*|confess\w*|confirm\w*|told|promis\w*|complain\w*|agreed to|denied|denies)\b", re.I)
LARGE = re.compile(r"\b(?:lakhs?|crores?|thousands?|millions?)\b", re.I)
SAYS_OK = re.compile(r"\b(?:agrees?|match(?:es)?|consistent|correct|in order|accurate|adds? up|fits?|no (?:mismatch|problem|issue|sign|concern|gap)s?)\b", re.I)
NOT = re.compile(r"\b(?:not|no longer|never|cannot|dis\w+|doesn't|don't|didn't|isn't|aren't|can't|won't|fails? to|without|only|if|unless|until|before)\b|n't\b", re.I)
PLAIN = set("""a an and are as at be been being but by can could did do does for from had has have how if in into is it its may more most must no not of on or our over should so some such than
that the their them then there these they this those to under up was were what when where which while who will with would you your also because before after again still yet very just only each every other
another any all both same about against between through during within applicant officer file files note document documents paper papers statement statements bank form figure figures number numbers amount amounts
row rows month months monthly year years show shows shown showing say says said see seen look looks need needs needed ask check checks checked find found give gives given get gets make makes made new
review please here one two first second next result results evidence loan""".split())


def _numbers(text):
    out = set()
    for m in NUM.finditer(text):
        if m.group(1):
            out.add(("rs", round(float(m.group(1).replace(",", "").rstrip(".")) * 100)))
        else:
            out.add(("n", float(m.group(2).replace(",", ""))))
    return out


def _spelled(text):
    """Numbers written as words. 'One' is left out, because it is mostly not a count."""
    return {(w, float(WORDS[w])) for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS and w not in ("one", "zero")} | {(m.lower(), None) for m in LARGE.findall(text) + PART.findall(text)}


def _known(e):
    """Every number a piece of evidence can back up."""
    out = _numbers(e["title"] + " " + e["why"])
    out |= {("n", float(n)) for n in e.get("rows", [])}

    def walk(v):
        if isinstance(v, bool) or v is None:
            return
        if isinstance(v, (int, float)):
            out.add(("rs", round(v)))
            out.add(("n", float(v)))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(e.get("data", {}))
    return out


def _stem(w):
    for end in ("ments", "ment", "ings", "ing", "ies", "ed", "es", "s", "ly"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            w = w[: -len(end)] + ("y" if end == "ies" else "")
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


ALIKE = {}
for group in (("salary", "pay", "wage", "income", "earning", "credit", "payslip", "slip", "takehome"), ("mismatch", "disagree", "differ", "contradict", "conflict", "wrong", "change", "alter", "edit", "different", "modify", "doesnt", "match"),
              ("instalment", "emi", "repayment", "payment"), ("missing", "absent", "undeclared", "hidden", "omit", "declare"), ("low", "lower", "small", "less", "smaller", "below"), ("high", "higher", "large", "more", "bigger", "above", "overstate", "raise"),
              ("hidden", "under", "underneath", "beneath", "cover", "older", "old", "previous", "earlier"), ("unusual", "odd", "strange", "stand", "pattern"), ("original", "likely", "real", "true", "actual", "under", "expected"), ("limit", "cap", "cross", "exceed", "fit"), ("risk", "band", "score"), ("total", "sum", "summary", "top")):
    for w in group:
        ALIKE.setdefault(_stem(w), set()).update(_stem(x) for x in group)


def _content(text):
    return [_stem(w) for w in re.findall(r"[a-z]+", re.sub(r"['’]", "", text.lower())) if w not in PLAIN and len(w) > 2 and w not in WORDS]


def _about(sentence, source):
    """Share of the sentence's own words that its evidence or rule also talks about."""
    ws = _content(sentence)
    if not ws:
        return 1.0
    return sum(any(x in source for x in {w} | ALIKE.get(w, set())) for w in ws) / len(ws)


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z₹0-9])", text.strip()) if s]


def verify(note, ev, rules):
    """Return a list of problems. An empty list means the note may be shown."""
    bad = []
    want = advice_for(ev)
    if note.get("advice") != want:
        bad.append(f"The advice must be '{want}' for this evidence, not '{note.get('advice')}'.")
    points = note.get("points") if isinstance(note.get("points"), list) else []
    if not points:
        bad.append("The note has no points.")
    for i, p in enumerate(points, 1):
        ids = p.get("evidence") or []
        missing = [k for k in ids if k not in ev]
        if not ids or missing:
            bad.append(f"Point {i} cites evidence that doesn't exist: {', '.join(missing) or 'none given'}.")
            continue
        rule = rules.get(p.get("rule", ""))
        if rule is None:
            bad.append(f"Point {i} cites a rule that doesn't exist: {p.get('rule')}.")
            continue
        cited = [ev[k] for k in ids]
        words = " ".join(e["title"] + " " + e["why"] + " " + e["check"] + " " + " ".join(x["label"] for x in e.get("data", {}).get("reasons", []) if isinstance(x, dict)) for e in cited)
        known = set().union(*(_known(e) for e in cited)) | _numbers(rule["text"])
        spelled = _spelled(words + " " + rule["text"])
        source = set(_content(words + " " + rule["text"] + " " + rule["topic"]))
        clash = all(e["kind"] in ("tamper", "gap") for e in cited)
        for t in sentences(str(p.get("text", ""))):
            for kind, v in sorted(_numbers(t)):
                if (kind, v) not in known:
                    bad.append(f"Point {i} uses {rs(int(v)) if kind == 'rs' else f'{v:g}'}, which its evidence doesn't show.")
            for w, v in sorted(_spelled(t), key=str):
                if (w, v) not in spelled and (v is None or ("n", v) not in known):
                    bad.append(f"Point {i} says '{w}', which its evidence doesn't show.")
            heard = HEARSAY.search(t)
            if heard and not HEARSAY.search(words + " " + rule["text"]):
                bad.append(f"Point {i} says someone '{heard.group(0).lower()}', and no evidence shows that.")
            if _about(t, source) < 0.5:
                bad.append(f"Point {i} says something its evidence doesn't: \"{t[:90]}\"")
            elif clash and SAYS_OK.search(t) and not NOT.search(t) and not any(t.strip() in e["title"] + ". " + e["why"] for e in cited):
                bad.append(f"Point {i} says the opposite of its evidence: \"{t[:90]}\"")
    text = " ".join([str(note.get("headline", ""))] + [str(p.get("text", "")) for p in points] + [str(s) for s in note.get("steps", [])])
    text = ALLOWED.sub(" ", text)
    for w in sorted({m.lower() for m in ACCUSE.findall(text)}):
        bad.append(f"The note says '{w}'. It may describe the papers but never accuse a person.")
    for m in DECIDE.finditer(text):
        bad.append(f"The note says '{m.group(0).lower()}'. Only the officer can decide that.")
    shown = {k for p in points for k in (p.get("evidence") or [])}
    hard = of_kind(ev, "tamper")
    if hard and not shown & set(hard):
        bad.append("The note leaves out the main mismatch.")
    if of_kind(ev, "gap") and want == "incomplete" and not shown & set(of_kind(ev, "gap")):
        bad.append("The note leaves out what is missing.")
    return bad
