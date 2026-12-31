"""Web server. Serves the demo page and streams the agent's steps to it."""
import base64
import binascii
import json
import sqlite3
import threading
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import llm
from .agent import Agent, Run
from .bank import make_case
from .cases import Cases
from .challenger import Challenger
from .checks import run_checks
from .duel import Exam, round_one
from .intake import CannotRead, add_payslips, from_csv, from_pdf
from .memory import Memory
from .rules import Rules

ROOT = Path(__file__).parent.parent
app = FastAPI(title="Parakh")
lock = threading.Lock()


class Store:
    """Lessons survive a restart. Only the pattern numbers are kept, never a file."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("create table if not exists lessons (id integer primary key, trick text, who text, z text)")

    def load(self):
        return [{"id": i, "trick": t, "who": w, "z": json.loads(z)} for i, t, w, z in self.db.execute("select * from lessons order by id")]

    def save(self, e):
        self.db.execute("insert into lessons values (?,?,?,?)", (e["id"], e["trick"], e["who"], json.dumps(e["z"])))
        self.db.commit()

    def clear(self):
        self.db.execute("delete from lessons")
        self.db.commit()


rules, memory, challenger = Rules(), Memory(), Challenger()
exam = Exam(memory)
cases = Cases(ROOT / "data" / "cases.db")
agent = Agent(rules, memory, cases)
store = Store(ROOT / "data" / "memory.db")
runs = {}
counter = {"seed": 1000000}


def restore():
    memory.episodes[:] = store.load()
    memory.models.clear()
    for t in dict.fromkeys(e["trick"] for e in memory.episodes):
        memory.refit(t)


restore()


def lines(events):
    def gen():
        for e in events:
            yield json.dumps(e, ensure_ascii=False) + "\n"
    return StreamingResponse(gen(), media_type="application/x-ndjson")


@app.get("/api/health")
def health():
    return {"engine": "python", "llm": llm.ready(), "lessons": len(memory.episodes), "cases": len(cases.all())}


def unpack(text, what):
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, f"The {what} didn't arrive in one piece. Try again.") from None
    if len(data) > 12_000_000:
        raise HTTPException(413, f"The {what} is larger than 12 MB.")
    return data


@app.post("/api/read")
def read(file: str = Body(...), name: str = Body(""), slips: str = Body(""), password: str = Body(""), slips_password: str = Body("")):
    """Read a PDF or CSV sent as base64. It is read in memory and never saved."""
    data = unpack(file, "statement")
    try:
        docs = from_csv(data.decode("utf-8-sig", "replace")) if name.lower().endswith(".csv") else from_pdf(data, password)
        return add_payslips(docs, unpack(slips, "payslip file"), slips_password) if slips else docs
    except CannotRead as e:
        raise HTTPException(422, str(e)) from None


@app.get("/api/case/{seed}")
def case(seed: int):
    return make_case(seed)


@app.post("/api/run")
def run(docs: dict = Body(...), live: bool = Body(False), spoil: bool = Body(False)):
    r = Run(agent, docs, live, pace=0.38, spoil=spoil)
    runs[r.id] = r
    if len(runs) > 50:
        runs.pop(next(iter(runs)))
    return lines(r.events())


@app.post("/api/stop/{rid}")
def stop(rid: str):
    if rid not in runs:
        raise HTTPException(404, "No such review.")
    runs[rid].stop()
    return {"ok": True}


@app.post("/api/decide/{rid}")
def decide(rid: str, choice: str = Body(...), reason: str = Body("")):
    if rid not in runs:
        raise HTTPException(404, "No such review.")
    try:
        return {"log": runs[rid].decide(choice, reason)}
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/examine")
def examine(docs: dict = Body(..., embed=True)):
    return {"findings": run_checks(docs), "look": (agent.pattern if docs.get("kind") == "real" else memory).look(docs)}


@app.post("/api/learn")
def learn(docs: dict = Body(...), trick: str = Body(...), who: str = Body("you")):
    with lock:
        e = memory.learn(docs, trick, who)
        store.save(e)
    return {"id": e["id"], "exam": exam.mark(memory)}


@app.post("/api/attack")
def attack():
    with lock:
        counter["seed"] += 1
        n = len(memory.episodes)
        out = round_one(challenger, memory, exam, counter["seed"])
        if len(memory.episodes) > n:
            store.save(memory.episodes[-1])
    return out


@app.get("/api/memory")
def lessons():
    return {"lessons": [{k: e[k] for k in ("id", "trick", "who")} for e in memory.episodes], "exam": exam.mark(memory), "stats": challenger.stats}


@app.get("/api/cases")
def earlier():
    return [{k: c[k] for k in ("id", "day", "employer", "found", "advice", "choice", "reason")} for c in cases.all()]


@app.post("/api/cases/clear")
def forget_cases():
    with lock:
        cases.clear()
    return {"ok": True}


@app.post("/api/reset")
def reset():
    global challenger
    with lock:
        store.clear()
        restore()
        memory.line = None
        challenger = Challenger()
    return {"ok": True}


@app.get("/api/rules")
def search(q: str):
    return rules.search(q, 4)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
