import argparse
import collections
import csv
import random
import sqlite3
import statistics as S
from pathlib import Path
from .config import ROOT


def holm(ps):
    idx = sorted((i for i, p in enumerate(ps) if p is not None), key=lambda i: ps[i])
    out, m, prev = [None] * len(ps), len(idx), 0.0
    for rank, i in enumerate(idx):
        prev = min(1.0, max(prev, (m - rank) * ps[i]))
        out[i] = prev
    return out


def boot(units, reps, seed=20260920):
    rng = random.Random(seed)
    keys = list(units)
    means = []
    for _ in range(reps):
        ds = []
        for u in (rng.choice(keys) for _ in keys):
            pool = units[u]
            ds.extend(rng.choice(pool) for _ in pool)
        means.append(S.mean(ds))
    means.sort()
    n = len(means)
    p = min(1.0, 2 * min(sum(m <= 0 for m in means), sum(m >= 0 for m in means)) / n)
    return means[int(0.025 * n)], means[int(0.975 * n) - 1], S.pstdev(means), p


def pairs(a_rows, b_rows, key):
    def agg(rows):
        g = collections.defaultdict(list)
        for r in rows:
            if r["det_pass"] is not None:
                g[key(r)].append(r["det_pass"])
        return {k: S.mean(v) for k, v in g.items()}
    a, b = agg(a_rows), agg(b_rows)
    return [(k, a[k], b[k]) for k in a if k in b]


def tests(con, label, tier):
    w = f"label='{label}' and fresh=1 and model_ok=1" + (" and lite=1" if tier == "lite" else "")
    R = lambda sql: [dict(r) for r in con.execute(sql)]
    u2 = R(f"select * from runs where regime='understanding' and {w}")
    cell = lambda c, m: [r for r in u2 if r["condition"] == c and r["arm"] == m]
    k2 = lambda r: r["task_id"]
    ev = {r["task_id"]: r["unit"] for r in u2}
    ch = R(f"select * from runs where regime='chain' and {w}")
    k1 = lambda r: (r["unit"], r["seed"])
    rv = R(f"select * from runs where regime='revision' and role='N' and arm in ('M1', 'M3') and {w}")
    ev3 = {r["task_id"]: r["unit"] for r in rv}
    lg = R(f"select * from runs where regime='long' and role='heldout' and {w}")
    kl = lambda r: (r["unit"], r["seed"], r["position"])
    return [
        ("Relevant experience raises accuracy", "relevant vs. unrelated experience", pairs(cell("C2", "M3"), cell("C1", "M1"), k2), lambda k: ev[k]),
        ("Structured memory beats session logs", "structured memory vs. session logs", pairs(cell("C2", "M3"), cell("C2", "M1"), k2), lambda k: ev[k]),
        ("Reuse keeps accuracy", "third vs. first query", pairs([r for r in ch if r["position"] == 3], [r for r in ch if r["position"] == 1], k1), lambda k: k[0]),
        ("Updating memory helps after the change", "updated vs. old experience", pairs([r for r in rv if r["condition"] == "B2"], [r for r in rv if r["condition"] == "B0"], k2), lambda k: ev3[k]),
        ("Programs keep held-out accuracy", "notes + programs vs. no memory", pairs([r for r in lg if r["arm"] == "systemized"], [r for r in lg if r["arm"] == "reset"], kl), lambda k: k[0]),
    ]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--tier", default="full", choices=["lite", "full"])
    ap.add_argument("--reps", type=int, default=10000)
    ap.add_argument("--db", default=str(ROOT / "results" / "runs.sqlite"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    rows = []
    for claim, comp, prs, unit_of in tests(con, a.label, a.tier):
        if not prs:
            rows.append({"claim": claim, "comparison": comp, "n_pairs": 0})
            continue
        d = [x - y for _, x, y in prs]
        disc = [x for x in d if x]
        k = sum(1 for x in disc if x > 0)
        units = collections.defaultdict(list)
        for key, x, y in prs:
            units[unit_of(key)].append(x - y)
        lo, hi, se, p_boot = boot(units, a.reps)
        rows.append({"claim": claim, "comparison": comp, "n_pairs": len(prs), "n_units": len(units), "delta": round(S.mean(d), 3), "ci_lo": round(lo, 3), "ci_hi": round(hi, 3),
                     "wins": k, "losses": len(disc) - k, "ties": len(prs) - len(disc), "p": round(p_boot, 4), "detectable_delta": round(2.8 * se, 3)})
    fam = rows[:4]
    for r, p in zip(fam, holm([r.get("p") for r in fam])):
        r["p_holm"] = None if p is None else round(p, 4)
    cols = ["claim", "comparison", "n_pairs", "n_units", "delta", "ci_lo", "ci_hi", "wins", "losses", "ties", "p", "p_holm", "detectable_delta"]
    out = Path(a.out or ROOT / "results" / f"paired_{a.label}_{a.tier}.csv")
    with open(out, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=cols)
        wr.writeheader()
        for r in rows:
            wr.writerow({c: r.get(c) for c in cols})
    for r in rows:
        print({c: r.get(c) for c in cols})


if __name__ == "__main__":
    main()
