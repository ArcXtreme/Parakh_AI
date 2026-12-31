"""The duel: the challenger attacks, Parakh learns from each miss, and a
separate exam it never trains on measures whether it really improved."""
from .bank import make_case
from .challenger import KEYS, Challenger
from .checks import tampered
from .features import features

PER_TRICK, GENUINE = 10, 200


class Exam:
    """100 altered files and 200 genuine ones, used only for measuring."""

    def __init__(self, memory, start=700000):
        c = Challenger()
        self.fakes = []
        for k in KEYS:
            for i in range(PER_TRICK):
                d = c.attack(start + 37 * i, k)[2]
                self.fakes.append((k, bool(tampered(d)), memory.scale(features(d))))
        clean = [make_case(start + 100000 + i) for i in range(GENUINE)]
        self.genuine = [(bool(tampered(d)), memory.scale(features(d))) for d in clean]

    def mark(self, memory):
        def flag(z):
            return bool(memory.models) and memory.oddness(z)[0] > memory.line
        by = {k: 0 for k in KEYS}
        for k, rule, z in self.fakes:
            by[k] += rule or flag(z)
        alarms = sum(r or flag(z) for r, z in self.genuine)
        return {"caught": sum(by.values()), "of": len(self.fakes), "by": {k: v * 100 // PER_TRICK for k, v in by.items()}, "false_alarms": alarms, "genuine": len(self.genuine)}


def round_one(challenger, memory, exam, seed):
    """One attack. Learn only if it got past."""
    trick, _, fake = challenger.attack(seed)
    hard = tampered(fake)
    look = memory.look(fake)
    caught = bool(hard) or look["flag"]
    challenger.record(trick, not caught)
    lesson = None
    if not caught:
        lesson = memory.learn(fake, trick)["id"]
    how = hard[0]["title"] if hard else (f"Pattern like lesson {look['like']['id']}" if caught else "Every check passed")
    return {"trick": trick, "caught": caught, "by": "sums" if hard else "memory" if caught else None, "how": how, "lesson": lesson, "exam": exam.mark(memory)}
