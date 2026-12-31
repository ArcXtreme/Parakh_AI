"""An action log where every entry is sealed to the one before it.

Change any old entry and every later seal stops matching.
"""
import hashlib
from datetime import datetime


class Log:
    def __init__(self):
        self.entries = []

    @staticmethod
    def seal(prev, e):
        return hashlib.sha256("\n".join([prev, str(e["i"]), e["at"], e["who"], e["what"], e["detail"]]).encode()).hexdigest()

    def add(self, who, what, detail=""):
        e = {"i": len(self.entries) + 1, "at": datetime.now().astimezone().isoformat(timespec="seconds"), "who": who, "what": what, "detail": detail}
        e["seal"] = self.seal(self.entries[-1]["seal"] if self.entries else "start", e)
        self.entries.append(e)
        return e

    def broken_at(self):
        prev = "start"
        for e in self.entries:
            if self.seal(prev, e) != e["seal"]:
                return e["i"]
            prev = e["seal"]
        return None
