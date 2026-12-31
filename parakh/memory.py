"""Parakh's memory of what fooled it, and the pattern model it trains on that.

Fixed sums live in checks.py. This part handles files whose sums all agree.
Each fake that got past is kept as an episode. Each kind of trick gets its
own small specialist: a logistic regression fitted on that trick's episodes
against known genuine files. (One shared model forgot old tricks whenever it
learned a new one.) A file is judged by the specialist that finds it oddest,
and the alarm line is set again after every lesson so that about 3% of
separate genuine files would be flagged.
"""
import math

from .bank import make_case
from .features import NAMES, features

K = len(NAMES)
FALSE_ALARM = 0.03
REF_SEEDS = range(900000, 900240)   # genuine files used to fit
LINE_SEEDS = range(910000, 910300)  # other genuine files used to set the alarm line


def sigmoid(z):
    return 1 / (1 + math.exp(-z)) if z > -40 else 0.0


def solve(a, b):
    """Gaussian elimination with pivoting, small and dependency-free."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def fit_logistic(xs, ys, ws, ridge=1.0, steps=12):
    """Newton's method. Returns weights with the intercept last."""
    n = len(xs[0]) + 1
    beta = [0.0] * n
    rows = [x + [1.0] for x in xs]
    for _ in range(steps):
        g = [-ridge * b for b in beta]
        g[-1] = 0.0
        h = [[0.0] * n for _ in range(n)]
        for x, y, w in zip(rows, ys, ws):
            p = sigmoid(max(-30.0, min(30.0, sum(b * v for b, v in zip(beta, x)))))
            e, q = w * (y - p), w * p * (1 - p)
            for i in range(n):
                g[i] += e * x[i]
                t = q * x[i]
                for j in range(i, n):
                    h[i][j] += t * x[j]
        for i in range(n):
            for j in range(i):
                h[i][j] = h[j][i]
            h[i][i] += ridge if i < n - 1 else 1e-6
        d = solve(h, g)
        beta = [b + s for b, s in zip(beta, d)]
        if max(abs(s) for s in d) < 1e-7:
            break
    return beta


class Memory:
    def __init__(self, reference=None):
        if reference is None:
            reference = {"fit": [features(make_case(s)) for s in REF_SEEDS],
                         "line": [features(make_case(s)) for s in LINE_SEEDS]}
        fit = reference["fit"]
        self.mu = [sum(x[i] for x in fit) / len(fit) for i in range(K)]
        self.sd = [max(0.02, math.sqrt(sum((x[i] - self.mu[i]) ** 2 for x in fit) / len(fit))) for i in range(K)]
        self.good = [self.scale(x) for x in fit]
        self.line_set = [self.scale(x) for x in reference["line"]]
        self.episodes = []
        self.models = {}  # trick -> {beta, ranks}
        self.line = None

    def scale(self, x):
        return [max(-6.0, min(6.0, (v - m) / s)) for v, m, s in zip(x, self.mu, self.sd)]

    def learn(self, docs, trick, who="challenger"):
        z = self.scale(features(docs))
        e = {"id": len(self.episodes) + 1, "trick": trick, "who": who, "z": z}
        self.episodes.append(e)
        self.refit(trick)
        return e

    def refit(self, trick):
        pos = [e["z"] for e in self.episodes if e["trick"] == trick]
        n = len(self.good)
        w = min(n / len(pos), 20.0)
        beta = fit_logistic(self.good + pos, [0.0] * n + [1.0] * len(pos), [1.0] * n + [w] * len(pos))
        self.models[trick] = {"beta": beta, "ranks": sorted(dot(beta, z) for z in self.line_set)}
        odd = sorted(self.oddness(z)[0] for z in self.line_set)
        self.line = odd[int(len(odd) * (1 - FALSE_ALARM))]

    def oddness(self, z):
        """How far past genuine files the oddest specialist puts this one.

        0 is a typical genuine file and 1 is the 97th percentile of them,
        so scores from different specialists can be compared.
        """
        best, who = -1e9, None
        for trick, m in self.models.items():
            r = m["ranks"]
            mid, top = r[len(r) // 2], r[int(len(r) * (1 - FALSE_ALARM))]
            s = (dot(m["beta"], z) - mid) / max(top - mid, 0.05)
            if s > best:
                best, who = s, trick
        return best, who

    def look(self, docs):
        """Judge one file. Says nothing until there is something to remember."""
        if not self.models:
            return {"flag": False, "ready": False, "score": 0.0, "line": 0.0, "reasons": [], "like": None}
        z = self.scale(features(docs))
        s, trick = self.oddness(z)
        beta = self.models[trick]["beta"]
        parts = sorted(((-b * v, i) for i, (b, v) in enumerate(zip(beta, z))))
        reasons = [{"name": NAMES[i][0], "text": NAMES[i][1], "push": -c, "above": z[i] > 0} for c, i in parts[:3] if -c > 0.3]
        near = min((e for e in self.episodes if e["trick"] == trick),
                   key=lambda e: (sum((a - b) ** 2 for a, b in zip(e["z"], z)), e["id"]))
        return {"flag": s > self.line, "ready": True, "score": s, "line": self.line, "reasons": reasons,
                "like": {"id": near["id"], "trick": near["trick"], "who": near["who"]}}


def dot(beta, z):
    return sum(b * v for b, v in zip(beta, z)) + beta[-1]
