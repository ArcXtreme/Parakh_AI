"""Measure Parakh on files it never trained on. Writes data/results.json.

Everything here is invented data, and the fakes come from this project's own
challenger. These numbers say how the prototype does against that challenger.
They are not a claim about real fraud.
"""
import json
from pathlib import Path

from parakh.bank import make_case
from parakh.challenger import KEYS, Challenger
from parakh.checks import tampered
from parakh.features import features
from parakh.memory import Memory

RUNS, ATTACKS, PER, GENUINE = 10, 30, 50, 1000
ref = Memory()
c = Challenger()
fakes = [(k, bool(tampered(d)), ref.scale(features(d))) for k in KEYS for i in range(PER) for d in [c.attack(3000000 + 41 * i, k)[2]]]
clean = [ref.scale(features(make_case(3500000 + i))) for i in range(GENUINE)]
clean_rule = sum(bool(tampered(make_case(3500000 + i))) for i in range(GENUINE))


def mark(m):
    def flag(z):
        return bool(m.models) and m.oddness(z)[0] > m.line
    by = {k: 0 for k in KEYS}
    for k, rule, z in fakes:
        by[k] += rule or flag(z)
    return sum(by.values()) / len(fakes), sum(map(flag, clean)) / GENUINE, {k: v / PER for k, v in by.items()}


curves, alarms, by_all = [], [], {k: [] for k in KEYS}
for run in range(RUNS):
    m, ch, curve = Memory(), Challenger(), []
    curve.append(mark(m)[0])
    for a in range(ATTACKS):
        trick, _, fake = ch.attack(4000000 + run * 1000 + a)
        past = not tampered(fake) and not m.look(fake)["flag"]
        ch.record(trick, past)
        if past:
            m.learn(fake, trick)
        got, fa, by = mark(m)
        curve.append(got)
    curves.append(curve); alarms.append(fa)
    for k in KEYS:
        by_all[k].append(by[k])
mean = lambda xs: sum(xs) / len(xs)
out = {
    "fakes": len(fakes), "genuine": GENUINE, "runs": RUNS, "attacks": ATTACKS,
    "before": round(mean([c[0] for c in curves]), 3), "after": round(mean([c[-1] for c in curves]), 3),
    "after_range": [round(min(c[-1] for c in curves), 3), round(max(c[-1] for c in curves), 3)],
    "false_alarms": round(mean(alarms), 3), "false_alarm_range": [round(min(alarms), 3), round(max(alarms), 3)],
    "rule_false_alarms": clean_rule,
    "by_trick": {k: round(mean(v), 2) for k, v in by_all.items()},
    "curve": [round(mean([c[i] for c in curves]), 3) for i in range(ATTACKS + 1)],
}
(Path(__file__).parent / "data/results.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
