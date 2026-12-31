"""Run with:  python -m pytest -q"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from parakh.agent import Agent, Run  # noqa: E402
from parakh.bank import make_case  # noqa: E402
from parakh.cases import Cases  # noqa: E402
from parakh.challenger import KEYS, Challenger, repair  # noqa: E402
from parakh.checks import run_checks, tampered  # noqa: E402
from parakh.duel import Exam, round_one  # noqa: E402
from parakh.features import features  # noqa: E402
from parakh.intake import CannotRead, add_payslips, from_csv, from_pdf  # noqa: E402
from parakh.memory import Memory  # noqa: E402
from parakh.note import advice_for, verify  # noqa: E402
from parakh.real import KEYS as REAL_KEYS, Pattern, alter_real, features_real, fits_real  # noqa: E402
from parakh.rules import Rules  # noqa: E402
import samples  # noqa: E402

SAMPLES = ROOT / "web/samples"


def paper(name, form):
    d = add_payslips(from_pdf((SAMPLES / name).read_bytes()), (SAMPLES / "payslips.pdf").read_bytes())
    d["form"] = json.loads((SAMPLES / "forms.json").read_text(encoding="utf-8"))[form]
    return d


@pytest.fixture(scope="module")
def memory():
    return Memory()


def review(agent, docs, spoil=False):
    r, steps = Run(agent, docs, spoil=spoil), []
    for e in r.events():
        if e["type"] == "step":
            steps.append(e["step"])
        if e["type"] == "note":
            return r, steps, e
    raise AssertionError("no note")


def test_genuine_files_raise_no_alarm():
    assert not [s for s in range(3000) if tampered(make_case(s))]


@pytest.mark.parametrize("field", ["credit", "debit", "balance"])
def test_any_single_changed_number_is_found_at_its_row(field):
    missed = wrong = total = 0
    for s in range(60):
        base = make_case(s)
        for i, r in enumerate(base["statement"]["rows"]):
            if not r[field]:
                continue
            total += 1
            d = json.loads(json.dumps(base))
            d["statement"]["rows"][i][field] += 100 * (1 + (i * 37 + s) % 9000)
            f = tampered(d)
            missed += not f
            wrong += not f or r["n"] not in f[0]["rows"]
    assert total > 500 and missed == 0 and wrong == 0


def test_every_sums_trick_is_caught_and_no_pattern_trick_is():
    c = Challenger()
    for k in KEYS[:5]:
        assert all(tampered(c.attack(4000 + s, k)[2]) for s in range(40)), k
    for k in KEYS[5:]:
        assert not any(tampered(c.attack(4000 + s, k)[2]) for s in range(40)), k


def test_learning_lifts_the_catch_rate_without_many_false_alarms(memory):
    memory.episodes.clear(); memory.models.clear()
    exam, c = Exam(memory), Challenger()
    before = exam.mark(memory)
    for i in range(20):
        after = round_one(c, memory, exam, 2000000 + i)["exam"]
    assert before["caught"] == 50 and before["false_alarms"] == 0
    assert after["caught"] >= 75
    assert after["false_alarms"] <= 0.06 * after["genuine"]


def test_agent_never_scores_a_file_that_contradicts_itself(memory):
    agent = Agent(Rules(), memory)
    d = Challenger().attack(9, "one_balance")[2]
    _, steps, e = review(agent, d)
    assert "score_risk" not in [s["tool"] for s in steps]
    assert e["note"]["advice"] == "refer"


def test_note_waits_for_the_officer_and_log_is_sealed(memory):
    r, _, _ = review(Agent(Rules(), memory), make_case(5))
    assert r.waiting
    log = r.decide("Approve", "Read the evidence")
    assert [e["who"] for e in log[-2:]] == ["Officer", "System"] and r.log.broken_at() is None
    with pytest.raises(ValueError):
        r.decide("Approve", "again")
    r.log.entries[3]["detail"] = "something else"
    assert r.log.broken_at() == 4


def test_stop_works_from_outside(memory):
    r = Run(Agent(Rules(), memory), make_case(5))
    seen = []
    for e in r.events():
        seen.append(e["type"])
        if seen.count("step") == 3:
            r.stop()
    assert seen[-1] == "stopped" and "note" not in seen and seen.count("step") == 3


def test_verifier_rejects_bad_notes(memory):
    rules = Rules()
    _, _, e = review(Agent(rules, memory), Challenger().attack(9, "one_balance")[2])
    good, ev = e["note"], e["evidence"]
    assert verify(good, ev, rules) == []

    def broken(**kw):
        n = json.loads(json.dumps(good)); n.update(kw); return verify(n, ev, rules)
    assert broken(advice="approve")
    assert broken(headline="This person is a criminal")
    assert broken(points=[{"text": "The gap is ₹99,99,999.", "evidence": ["F1"], "rule": "SP 2.1"}])
    assert broken(points=[{"text": "Looks odd.", "evidence": ["F77"], "rule": "SP 2.1"}])
    assert broken(points=[{"text": "Looks odd.", "evidence": ["F1"], "rule": "SP 9.9"}])


def test_rule_search():
    rules = Rules()
    qs = json.loads((ROOT / "tests/questions.json").read_text())["unseen"]
    top3 = sum(a in [r["id"] for r in rules.search(q, 3)] for q, a in qs)
    assert top3 >= len(qs) - 3


def test_the_three_sample_pdfs(memory):
    agent = Agent(Rules(), memory, Cases())
    r, steps, e = review(agent, paper("genuine-statement.pdf", "genuine"))
    assert e["note"]["advice"] == "smaller" and "score_risk" in [s["tool"] for s in steps]
    r.decide("Decline", "Too large")
    _, steps, e = review(agent, paper("clumsy-edit.pdf", "clumsy"))
    tools = [s["tool"] for s in steps]
    assert e["note"]["advice"] == "refer" and tools.index("hold_assessment") == tools.index("check_balance") + 1 and "score_risk" not in tools
    r, steps, e = review(agent, paper("careful-edit.pdf", "careful"))
    ev = e["evidence"]
    assert not [x for x in ev.values() if x["check"] in ("balance", "totals", "interest")]  # every sum agrees
    first = next(x for x in ev.values() if x["check"] == "pdf")
    assert first["data"]["row"] == 62 and first["data"]["shown"] == 6100000 and first["data"]["expected"] == 4181800 and first["boxes"]
    assert ev["O"]["data"]["percent_likely"] > 50 >= ev["O"]["data"]["percent_shown"]
    assert "different income" in ev["M1"]["title"]
    r.decide("Refer", "")
    assert any("editing marks" in x["title"] for x in review(agent, paper("careful-edit.pdf", "careful"))[2]["evidence"].values())


def test_names_and_papers_are_not_kept(tmp_path, memory):
    agent = Agent(Rules(), memory, Cases(tmp_path / "cases.db"))
    d = paper("genuine-statement.pdf", "genuine")
    r, _, _ = review(agent, d)
    r.decide("Approve", "")
    raw = (tmp_path / "cases.db").read_bytes()
    assert d["form"]["name"].encode() not in raw and b"SHARMA KIRANA" not in raw
    assert not list(agent.graph.checkpointer.list({"configurable": {"thread_id": r.id}}))


def test_missing_payslips_are_asked_for(memory):
    d = make_case(5)
    d["slips"] = []
    _, steps, e = review(Agent(Rules(), memory), d)
    assert "request_documents" in [s["tool"] for s in steps] and "score_risk" not in [s["tool"] for s in steps]
    assert e["note"]["advice"] == "incomplete"


def test_a_broken_tool_is_tried_again_and_never_ends_in_approval(memory):
    agent, real_use, seen = Agent(Rules(), memory), Agent.use, []

    def flaky(tool, args, docs, ev):
        seen.append(tool)
        if tool == "check_interest" and seen.count(tool) == 1:
            raise TimeoutError
        if tool == "check_form":
            raise TimeoutError
        return real_use(agent, tool, args, docs, ev)
    agent.use = flaky
    _, steps, e = review(agent, make_case(5))
    tries = {s["tool"]: s["tries"] for s in steps}
    assert tries["check_interest"] == 2 and tries["check_form"] == 2 and tries["check_balance"] == 1
    assert e["note"]["advice"] == "incomplete" and [x["check"] for x in e["evidence"].values() if x["kind"] == "gap"] == ["check_form"]


def test_the_verifier_sends_a_spoiled_draft_back(memory):
    r = Run(Agent(Rules(), memory), paper("careful-edit.pdf", "careful"), spoil=True)
    checks = [e for e in r.events() if e["type"] == "verify"]
    assert [c["ok"] for c in checks] == [False, True] and any("forged" in p for p in checks[0]["problems"])


def claims_marked(memory):
    agent, ev = Agent(Rules(), memory, Cases()), {}
    for name, form in (("genuine-statement.pdf", "genuine"), ("careful-edit.pdf", "careful")):
        r, _, e = review(agent, paper(name, form))
        ev[form] = e["evidence"]
        r.decide("Refer", "")
    out = {}
    for part, sides in json.loads((ROOT / "tests/claims.json").read_text(encoding="utf-8")).items():
        if part == "note":
            continue
        for want, rows in sides.items():
            for f, text, ids, rule in rows:
                hard = [k for k, x in ev[f].items() if x["kind"] == "tamper"][:1]
                pts = [{"text": text, "evidence": ids, "rule": rule}] + [{"text": ev[f][k]["title"], "evidence": [k], "rule": "SP 2.1"} for k in hard]
                out.setdefault((part, want), []).append(verify({"advice": advice_for(ev[f]), "headline": "Note", "points": pts, "steps": []}, ev[f], agent.rules))
    return out


def test_verifier_on_sentences_it_was_not_tuned_on(memory):
    got = claims_marked(memory)
    assert all(got["unseen", "false"]) and sum(not p for p in got["unseen", "true"]) >= 13


def test_every_layout_is_read_and_every_visible_edit_is_seen():
    r = samples.test(n=6)
    assert r["genuine"]["rows"] == r["genuine"]["rows_right"] and not r["genuine"]["flagged"]
    assert all(r["edited"][k][0] == r["edited"][k][1] for k in ("cover", "font", "size", "moved"))


def test_unreadable_files_get_a_clear_answer():
    for data in (b"hello", b"%PDF-1.4 broken"):
        with pytest.raises(CannotRead):
            from_pdf(data)
    with pytest.raises(CannotRead):
        from_csv("a,b,c\n1,2,3\n")


def test_real_loans_run_end_to_end(memory):
    agent = Agent(Rules(), memory)
    for d in json.loads((ROOT / "data/real_loans.json").read_text(encoding="utf-8")):
        _, steps, e = review(agent, {k: v for k, v in d.items() if k != "outcome"})
        assert "₹" not in json.dumps([e["note"], e["evidence"]], ensure_ascii=False)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_browser_engine_gives_the_same_answers(tmp_path):
    files, slips = {}, {}
    for i in range(24):
        case = make_case(700 + i)
        style = [None, *samples.STYLES][i % 6]
        edits, lay = {}, i % 4
        if style:
            new, changed = samples.raise_salary(case, "2026-09", 1.5, 3)
            look = samples.STYLES[style]("", samples.Rng(i))
            edits = {k: {**look, **({"old": v} if style == "cover" else {})} for k, v in changed.items()}
        (tmp_path / f"st{i:02d}.pdf").write_bytes(samples.draw_statement(new if style else case, lay, edits))
        (tmp_path / f"slips{i:02d}.pdf").write_bytes(samples.draw_payslips(case))
    rows = "\n".join(f"{r['date']},{r['text']},{r['debit'] / 100},{r['credit'] / 100},{r['balance'] / 100}" for r in make_case(3)["statement"]["rows"])
    (tmp_path / "plain.csv").write_text("Date,Narration,Withdrawal,Deposit,Balance\n" + rows)
    js = json.loads(subprocess.run(["node", str(ROOT / "tests/dump.js"), str(tmp_path)], capture_output=True, text=True, check=True, encoding="utf-8").stdout)

    def same(a, b, where="", near=1e-6):
        if isinstance(a, dict):
            assert set(a) == set(b), f"{where}: {set(a) ^ set(b)}"
            for k in a:
                same(a[k], b[k], f"{where}.{k}", near)
        elif isinstance(a, list):
            assert len(a) == len(b), where
            for i, (x, y) in enumerate(zip(a, b)):
                same(x, y, f"{where}[{i}]", near)
        elif isinstance(a, float) or isinstance(b, float):
            assert abs(a - b) <= near, f"{where}: {a} {b}"
        else:
            assert a == b, f"{where}: {a!r} {b!r}"
    for s, c in enumerate(js["cases"]):
        same(make_case(s), c, f"case {s}")
    looks = []
    for k in KEYS:
        for s in range(12):
            d = Challenger().attack(5000 + s, k)[2]
            j = js["altered"][k][s]
            same(d, j["docs"], f"{k} {s}")
            same(run_checks(d), j["found"], f"{k} {s} findings")
            same(features(d), j["x"], f"{k} {s} features")
            looks.append(d)
    m = Memory(); exam, c = Exam(m), Challenger()
    for i in range(40):
        same(round_one(c, m, exam, 1000001 + i), js["attacks"][i], f"attack {i}")
    for d, j in zip(looks, js["looks"]):
        same(m.look(d), j, "look")
    agent = Agent(Rules(), m, Cases())
    docs = [make_case(s) for s in range(60)] + [Challenger().attack(5000 + s, k)[2] for k in KEYS for s in range(4)]
    for i, (d, j) in enumerate(zip(docs, js["reviews"])):
        _, steps, e = review(agent, d)
        same(steps, j["steps"], f"review {i}")
        same(e["note"], j["note"], f"note {i}")
        same(e["evidence"], j["evidence"], f"evidence {i}")
    p, k = Pattern(), 0
    for i, d in enumerate(json.loads((ROOT / "data/real_loans.json").read_text(encoding="utf-8"))):
        for t in [None] + [t for t in REAL_KEYS if fits_real(t, d)]:
            a, j = alter_real(d, t, i) if t else d, js["real"][k]
            k += 1
            same(a, j["docs"], f"real {i} {t}")
            same(features_real(a), j["x"], f"real {i} {t} numbers", 1e-5)
            same(p.look(a), j["look"], f"real {i} {t} look", 1e-5)
            if "steps" in j:
                _, steps, e = review(agent, a)
                same(steps, j["steps"], f"real {i} {t} steps")
                same(e["note"], j["note"], f"real {i} {t} note")
    assert k == len(js["real"])
    for f, j in js["pdfs"].items():
        data = (tmp_path / f).read_bytes()
        same(from_csv(data.decode()) if f.endswith("csv") else add_payslips({"slips": []}, data) if f.startswith("slips") else from_pdf(data), j, f, 0.11)
    agent = Agent(Rules(), m, Cases())
    for (name, form, choice), j in zip([("genuine-statement.pdf", "genuine", "Decline"), ("clumsy-edit.pdf", "clumsy", "Refer")] + [("careful-edit.pdf", "careful", "Refer")] * 2, js["papers"]):
        r, steps, e = review(agent, paper(name, form), spoil=form == "careful")
        same(steps, j["steps"], name)
        same(e["note"], j["note"], name)
        same(e["evidence"], j["evidence"], name, 0.11)
        r.decide(choice, "")
    mine = [p for part in claims_marked(m).values() for p in part]
    assert [bool(p) for p in mine] == [bool(p) for p in js["claims"]]
    rules = Rules()
    for q, ids in js["search"].items():
        assert [r["id"] for r in rules.search(q, 4)] == ids, q
