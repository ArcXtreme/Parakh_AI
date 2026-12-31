"""The AI planner path, tested against a stand-in model on this computer."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from parakh.agent import Agent, Run  # noqa: E402
from parakh.bank import make_case  # noqa: E402
from parakh.memory import Memory  # noqa: E402
from parakh.rules import Rules  # noqa: E402


class FakeModel(BaseHTTPRequestHandler):
    """Skips most checks and first writes a note with an invented number."""
    plan = [("read_documents", {}), ("check_balance", {}), ("search_rules", {"query": "statement does not add up"})]
    notes = 0
    mode = "good"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls = type(self)
        if cls.mode == "down":
            self.send_response(500); self.end_headers(); return
        if body.get("tools"):
            n = sum(m["role"] == "tool" for m in body["messages"])
            if n < len(cls.plan):
                name, args = cls.plan[n]
                msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{n}", "type": "function", "function": {"name": name, "arguments": json.dumps({"why": "Because.", **args})}}]}
            else:
                msg = {"role": "assistant", "content": "FINISH"}
        else:
            ask = json.loads(body["messages"][0]["content"])
            cls.notes += 1
            f1 = ask["evidence"]["F1"]
            text = "The gap is ₹12,34,567." if cls.notes == 1 else f1["title"] + ". " + f1["why"]
            msg = {"role": "assistant", "content": "```json\n" + json.dumps({"advice": ask["format"]["advice"], "headline": "Send this to the fraud desk", "points": [{"text": text, "evidence": ["F1"], "rule": "SP 2.1"}], "steps": ["Pause the file."]}) + "\n```"}
        out = json.dumps({"choices": [{"message": msg}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)


@pytest.fixture
def fake(monkeypatch):
    s = HTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("PARAKH_LLM_URL", f"http://127.0.0.1:{s.server_port}/v1")
    monkeypatch.setenv("PARAKH_LLM_MODEL", "stand-in")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    FakeModel.notes, FakeModel.mode = 0, "good"
    yield FakeModel
    s.shutdown()


def broken_case():
    d = make_case(3)
    d["statement"]["rows"][30]["balance"] += 700000
    return d


def test_guard_rails_and_verifier_hold_an_ai_planner(fake):
    es = list(Run(Agent(Rules(), Memory()), broken_case(), use_llm=True).events())
    steps = [e["step"] for e in es if e["type"] == "step"]
    assert [s["by"] for s in steps[:3]] == ["AI planner"] * 3
    assert {s["tool"] for s in steps} >= {"check_interest", "check_payslips", "check_form", "hold_assessment", "recall_cases"}
    assert "guard rail" in {s["by"] for s in steps}
    assert [e["ok"] for e in es if e["type"] == "verify"] == [False, True]
    note = es[-1]["note"]
    assert note["by"] == "AI model" and note["advice"] == "refer"


def test_offline_planner_takes_over_when_the_model_is_down(fake):
    fake.mode = "down"
    es = list(Run(Agent(Rules(), Memory()), broken_case(), use_llm=True).events())
    assert es[-1]["type"] == "note" and es[-1]["note"]["by"] == "template"
