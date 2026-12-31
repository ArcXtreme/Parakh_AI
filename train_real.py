"""Train and test Parakh on real bank records.

python real_data.py --download     (once, 70 MB)
python train_real.py               (about three minutes)

Three things happen here:
  1. sums     every real statement is checked, then 112,000 single-number changes
  2. pattern  a model learns to tell real statements from copies altered so
              that every sum still agrees
  3. risk     a model learns from 682 real loans which ones were repaid

Accounts are split into groups that never mix. Real files of proven fraud
are not public, so the altered copies are made here from real statements.
"""
import json
import random
import time
from multiprocessing import Pool
from pathlib import Path

import lightgbm as lgb
import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import RepeatedStratifiedKFold, StratifiedKFold

from parakh.checks import check_balance, check_totals
from parakh.real import KEYS, NAMES, TOLERANCE, alter_real, features_real, fits_real, loan_facts
from parakh.rng import Rng
from real_data import accounts, loans, statements

HERE = Path(__file__).parent
PATTERN = KEYS[2:]
FALSE_ALARM = 0.03
QUIET = {"verbose": -1, "seed": 7, "deterministic": True, "num_threads": 2, "force_row_wise": True}


def group(account):
    g = random.Random(account * 31 + 5).random()
    return "learn" if g < 0.55 else "line" if g < 0.70 else "test"


def edits(job):
    """Change one number, four times over, and see whether the right row is blamed."""
    i, s = job
    out, g, rows = [], Rng(i * 13 + 7), s["statement"]["rows"]
    for k in range(4):
        r = rows[g.int(0, len(rows) - 1)]
        field = "balance" if k % 2 else ("credit" if r["credit"] else "debit")
        old, step = r[field], int(200 * 10 ** (3.5 * g.next()))  # 2 crowns up to about 6,000
        r[field] = old - step if g.chance(0.4) and old - step >= 0 else old + step
        f = check_balance(s)
        out.append((bool(f), any(r["n"] in x["rows"] for x in f)))
        r[field] = old
    return bool(check_balance(s) + check_totals(s)), out


def numbers(job):
    i, s = job
    out = [("genuine", features_real(s))]
    for t in PATTERN:
        if fits_real(t, s):
            d = alter_real(s, t, i)
            assert not check_balance(d) and not check_totals(d), (s["id"], t)
            out.append((t, features_real(d)))
    return group(s["account"]), out


def tree(node):
    """A tree as nested lists: [fact, limit, left, right, value] or a plain number at the end."""
    if "leaf_value" in node:
        return round(node["leaf_value"], 5)
    return [node["split_feature"], float(f"{node['threshold']:.7g}"), tree(node["left_child"]), tree(node["right_child"]), round(node["internal_value"], 5)]


def walk(t, x):
    while isinstance(t, list):
        t = t[2] if x[t[0]] <= t[1] else t[3]
    return t


def pattern(sets, out):
    X = {k: np.array([f for _, f in v]) for k, v in sets.items()}
    T = {k: np.array([t for t, _ in v]) for k, v in sets.items()}
    y = {k: (T[k] != "genuine").astype(int) for k in T}
    w = np.where(y["learn"] == 0, y["learn"].sum() / (y["learn"] == 0).sum(), 1.0)
    m = lgb.train({**QUIET, "objective": "binary", "num_leaves": 24, "learning_rate": 0.12, "min_data_in_leaf": 80, "bagging_fraction": 0.8, "bagging_freq": 1, "feature_fraction": 0.8},
                  lgb.Dataset(X["learn"], y["learn"], weight=w), 160)
    trees = [tree(t["tree_structure"]) for t in m.dump_model()["tree_info"]]
    raw = {k: m.predict(X[k], raw_score=True) for k in ("line", "test")}
    mine = np.array([sum(walk(t, x) for t in trees) for x in X["test"][:500]])
    assert abs(mine - raw["test"][:500]).max() < 0.02
    line = float(np.quantile(raw["line"][y["line"] == 0], 1 - FALSE_ALARM))
    hit, real = raw["test"] > line, T["test"] == "genuine"
    out["pattern"] = {
        "learned_from": int(len(y["learn"])), "learn_genuine": int((y["learn"] == 0).sum()), "test_genuine": int(real.sum()), "test_altered": int((~real).sum()),
        "caught": round(float(hit[~real].mean()), 4), "false_alarms": round(float(hit[real].mean()), 4), "auc": round(float(roc_auc_score(y["test"], raw["test"])), 4),
        "by_trick": {t: round(float(hit[T["test"] == t].mean()), 3) for t in PATTERN},
    }
    good = X["learn"][y["learn"] == 0]
    return {"names": NAMES, "trees": trees, "line": round(line, 4), "middle": [round(float(v), 5) for v in np.median(good, axis=0)]}


FACTS = ["share", "cushion", "low", "swing", "months"]
WAY = {"share": 1, "cushion": -1, "low": -1, "swing": 1, "months": 1}


def risk(rows, out):
    X = np.array([[f[k] for k in FACTS] for f, _, _ in rows], float)
    y = np.array([b for _, b, _ in rows])
    p = {**QUIET, "objective": "binary", "num_leaves": 2, "learning_rate": 0.05, "min_data_in_leaf": 20, "lambda_l2": 5, "monotone_constraints": [WAY[k] for k in FACTS]}

    def fit(i):
        return lgb.train(p, lgb.Dataset(X[i], y[i]), 150)
    aucs = [roc_auc_score(y[b], fit(a).predict(X[b])) for a, b in RepeatedStratifiedKFold(n_splits=5, n_repeats=10, random_state=7).split(X, y)]
    held = np.zeros(len(y))
    for a, b in StratifiedKFold(5, shuffle=True, random_state=7).split(X, y):
        held[b] = fit(a).predict(X[b], raw_score=True)
    fifths = np.array_split(np.argsort(held, kind="stable"), 5)
    # about one loan in eight is kept out of the final model, to be shown in the demo with their real outcome
    keep = np.array([random.Random(int(s["account"]) * 17 + 3).random() < 0.12 for _, _, s in rows])
    m = fit(np.where(~keep)[0])
    base, points = 0.0, {k: {} for k in FACTS}
    for t in m.dump_model()["tree_info"]:
        n = t["tree_structure"]
        if "leaf_value" in n:
            base += n["leaf_value"]
            continue
        points[FACTS[n["split_feature"]]].setdefault(float(f"{n['threshold']:.7g}"), [0.0, 0.0])
        c = points[FACTS[n["split_feature"]]][float(f"{n['threshold']:.7g}")]
        c[0] += n["left_child"]["leaf_value"]
        c[1] += n["right_child"]["leaf_value"]
    steps, seen = {}, X[~keep]
    for j, k in enumerate(FACTS):
        cuts = sorted(points[k])
        vals = [sum(points[k][c][0 if i <= q else 1] for q, c in enumerate(cuts)) for i in range(len(cuts) + 1)]
        mean = float(np.mean([vals[np.searchsorted(cuts, v, side="left")] for v in seen[:, j]])) if cuts else 0.0
        base += mean
        steps[k] = {"cuts": cuts, "points": [round(v - mean, 5) for v in vals]}
    raw = np.array([base + sum(steps[k]["points"][int(np.searchsorted(steps[k]["cuts"], v, side="left"))] for k, v in zip(FACTS, x)) for x in X])
    assert abs(raw - m.predict(X, raw_score=True)).max() < 0.01
    lines = [float(np.quantile(raw[~keep], q)) for q in (0.2, 0.4, 0.6, 0.8)]
    out["risk"] = {"loans": len(y), "bad": int(y.sum()), "auc": round(float(np.mean(aucs)), 3), "auc_sd": round(float(np.std(aucs)), 3),
                   "bad_by_band": [[int(y[i].sum()), len(i)] for i in fifths], "kept_out": int(keep.sum()), "kept_out_auc": round(float(roc_auc_score(y[keep], raw[keep])), 3)}
    model = {"facts": FACTS, "base": round(base, 5), "steps": steps, "lines": [round(v, 5) for v in lines], "bad_by_band": out["risk"]["bad_by_band"], "auc": out["risk"]["auc"], "loans": len(y), "bad": int(y.sum()),
             "range": {k: [round(float(np.quantile(seen[:, j], q)), 4) for q in (0.01, 0.99)] for j, k in enumerate(FACTS)}}
    return model, [rows[i][2] | {"outcome": "bad" if y[i] else "good"} for i in np.where(keep)[0]]


def main():
    t0 = time.time()
    acc = accounts()
    all_s = [{**s, "tolerance": TOLERANCE} for s in statements(acc)]
    out = {"transactions": sum(map(len, acc.values())), "accounts": len(acc), "statements": len(all_s), "rows": sum(len(s["statement"]["rows"]) for s in all_s)}
    print(out, round(time.time() - t0), "s")
    with Pool() as pool:
        e = pool.map(edits, enumerate(all_s), chunksize=200)
        x = pool.map(numbers, enumerate(all_s), chunksize=200)
    flat = [o for r in e for o in r[1]]
    out["sums"] = {"genuine_flagged": sum(r[0] for r in e), "edits": len(flat), "caught": sum(o[0] for o in flat), "right_row": sum(o[1] for o in flat)}
    print(out["sums"], round(time.time() - t0), "s")
    sets = {"learn": [], "line": [], "test": []}
    for g, rows in x:
        sets[g] += rows
    model = {"pattern": pattern(sets, out)}
    print(json.dumps(out["pattern"], indent=1), round(time.time() - t0), "s")
    rows = [(loan_facts(s, s["form"]["payment"], s["form"]["months"]), bad, {**s, "tolerance": TOLERANCE}) for s, bad, _ in loans(acc)]
    model["risk"], shown = risk(rows, out)
    print(json.dumps(out["risk"], indent=1))
    bad, good = [s for s in shown if s["outcome"] == "bad"], [s for s in shown if s["outcome"] == "good"]
    (HERE / "data/real_loans.json").write_text(json.dumps(bad + good[: 30 - len(bad)], ensure_ascii=False, separators=(",", ":")))
    (HERE / "data/real_model.json").write_text(json.dumps(model, separators=(",", ":")))
    (HERE / "data/real_results.json").write_text(json.dumps(out, indent=1))
    print("done in", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
