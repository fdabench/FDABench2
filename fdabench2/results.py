import collections
import glob
import json
import os
import sqlite3
import statistics as S
from pathlib import Path
from .audit import builds_tools, model_ok
from .config import RUNS, ROOT, task_dir
from .tasks import revision, revision_events, long_sequences, lite, chains, understanding_events, prices

COLS = ["run_dir", "label", "model", "harness", "regime", "unit", "condition", "arm", "seed", "position", "role", "task_id", "space", "det_pass",
        "tool_calls", "tokens", "uncached_input", "cached_input", "output_tokens", "ctx0", "usd", "usd_no_cache", "adapter_usd", "wall_ms", "recurrence", "task_revision", "fresh", "model_ok", "lite"]

def load(p):
    try:
        return json.load(open(p))
    except Exception:
        return None

def recurrence(event, task_id, answer):
    wf = (event.get("wrong_fingerprint") or {}).get(task_id) or {}
    if not wf:
        fp = load(task_dir(task_id) / "reference" / "fingerprints.json") or {}
        fp = fp.get("fingerprints", fp) if isinstance(fp, dict) else {}
        wf = {k: v.get("naive") for k, v in fp.items() if isinstance(v, dict) and isinstance(v.get("naive"), (int, float)) and "." not in k}
    if not wf or not isinstance(answer, dict):
        return None

    def eq(a, b):
        try:
            return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
        except Exception:
            return str(a) == str(b)
    return int(any(k in answer and eq(answer.get(k), v) for k, v in wf.items()))

def lite_units():
    L = lite()
    return {"chains": set(L["chains"]), "long": set(L["long_sequences"]), "understanding": set(L["understanding_events"]), "revision": set(L["revision_events"])}

def adapter_usd(state):
    p, seen, usd = prices(), set(), 0.0
    for f in sorted(Path(state).glob("adapter*/usage.jsonl")):
        for line in open(f):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            k = (r.get("ts"), r.get("stage"), r.get("input_tokens"), r.get("output_tokens"))
            if k in seen:
                continue
            seen.add(k)
            m = r.get("model") or "gpt-5.6-luna"
            pr = p.get(m) or p.get(m.split("/")[-1]) or p["gpt-5.6-luna"]
            usd += ((r.get("input_tokens") or 0) * pr["input"] + (r.get("output_tokens") or 0) * pr["output"]) / 1e6
    return usd

def add_adapter_cost(rows):
    units = collections.defaultdict(list)
    for r in rows:
        if r["regime"] in ("understanding", "revision") and r["arm"] in ("mem0", "zep"):
            units[str(Path(r["run_dir"]).parent)].append(r)
    for unit, rs in units.items():
        share = adapter_usd(Path(unit) / ".state") / len(rs)
        for r in rs:
            r["adapter_usd"] = round(share, 6)
            r["usd"] = round((r["usd"] or 0) + share, 6)
            r["usd_no_cache"] = round((r["usd_no_cache"] or 0) + share, 6)

def row(d, rec, label, regime, unit, condition, arm, seed, position, role, is_lite):
    c = load(Path(d) / "cost.json") or {}
    model, harness = label.split("__", 1) if "__" in label else (label, "codex")
    t = rec.get("task_id")
    tr = rec.get("task_revision")
    lv = revision(t) if t else None
    return {"run_dir": str(d), "label": label, "model": model, "harness": harness, "regime": regime, "unit": unit, "condition": condition, "arm": arm, "seed": seed,
            "position": position, "role": role, "task_id": t, "space": (t or "").split(".")[0], "det_pass": None if rec.get("det_pass") is None else int(bool(rec.get("det_pass"))),
            "tool_calls": c.get("tool_calls") if c.get("tool_calls") is not None else rec.get("tool_calls"), "tokens": c.get("total_tokens"), "uncached_input": c.get("uncached_input_tokens"),
            "cached_input": c.get("cached_input_tokens"), "output_tokens": c.get("output_tokens"), "ctx0": c.get("ctx0_tokens"), "usd": c.get("usd"), "usd_no_cache": c.get("usd_no_cache"),
            "wall_ms": c.get("wall_ms"), "recurrence": None, "task_revision": tr, "fresh": int(tr is None or tr == lv),
            "model_ok": int(model_ok(d, rec.get("harness") or harness, rec.get("model") or model)) if rec.get("model") else 1, "lite": int(is_lite)}

def scan(runs):
    LS = lite_units()
    rev = {e["event_id"]: e for e in revision_events()}
    seqs = {s["sequence_id"]: s for s in long_sequences()}
    chain_ids = {c["chain_id"] for c in chains()}
    targets = {e["event_id"]: set(e["targets"]) for e in understanding_events()}
    rows = []
    for label_dir in sorted(Path(runs).glob("*")):
        if not label_dir.is_dir():
            continue
        label = label_dir.name
        for d in glob.glob(f"{label_dir}/chains/*/s[0-9]*/[0-9][0-9]_*/record.json"):
            d = Path(d).parent
            rec = load(d / "record.json")
            chain, seed, pos = d.parent.parent.name, int(d.parent.name[1:]), int(d.name[:2])
            if chain not in chain_ids:
                continue
            rows.append(row(d, rec, label, "chain", chain, f"run_{pos}", "same_session", seed, pos, None, chain in LS["chains"]))
        for d in glob.glob(f"{label_dir}/understanding/*/*/s[0-9]*/*/record.json"):
            d = Path(d).parent
            rec = load(d / "record.json")
            if rec.get("phase") != "target":
                continue
            event, cell, seed = d.parent.parent.parent.name, d.parent.parent.name, int(d.parent.name[1:])
            if rec.get("task_id") not in targets.get(event, ()):
                continue
            cond, mem = cell.split(".")
            rows.append(row(d, rec, label, "understanding", event, cond, mem, seed, None, "target", event in LS["understanding"]))
        for d in glob.glob(f"{label_dir}/revision/*/*/s[0-9]*/*/record.json"):
            d = Path(d).parent
            rec = load(d / "record.json")
            if rec.get("phase") != "target":
                continue
            ev_branch, mem, seed = d.parent.parent.parent.name, d.parent.parent.name, int(d.parent.name[1:])
            event, branch = ev_branch.rsplit(".", 1)
            if event not in rev:
                continue
            e = rev[event]
            role = "K" if rec["task_id"] == e.get("K") else ("N" if rec["task_id"] in (e.get("N") or []) else "other")
            r = row(d, rec, label, "revision", event, branch, mem, seed, None, role, event in LS["revision"])
            if role == "N":
                ans = load(d / "submission" / "answer.json") or {}
                r["recurrence"] = recurrence(e, rec["task_id"], ans.get("answer", ans) if isinstance(ans, dict) else None)
            rows.append(r)
        for d in glob.glob(f"{label_dir}/long/*/*/s[0-9]*/[0-9][0-9]_*/record.json"):
            d = Path(d).parent
            rec = load(d / "record.json")
            seq, arm, seed, pos = d.parent.parent.parent.name, d.parent.parent.name, int(d.parent.name[1:]), int(d.name[:2])
            if seq not in seqs:
                continue
            roles = {t["task_id"]: t["role"] for t in seqs.get(seq, {}).get("tasks", [])}
            rows.append(row(d, rec, label, "long", seq, arm, arm, seed, pos, roles.get(rec.get("task_id"), rec.get("role")), seq in LS["long"]))
    add_adapter_cost(rows)
    return rows

def ingest(runs, out):
    rows = scan(runs)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(out)
    con.execute("drop table if exists runs")
    con.execute(f"create table runs ({', '.join(COLS)})")
    con.executemany(f"insert into runs values ({', '.join('?' * len(COLS))})", [[r.get(c) for c in COLS] for r in rows])
    con.commit()
    con.close()
    print(f"{len(rows)} records -> {out}")

def mean(v):
    v = [x for x in v if x is not None]
    return round(S.mean(v), 3) if v else None

def med(v):
    v = [x for x in v if x is not None]
    return round(S.median(v), 3) if v else None

def cost(ks):
    u = [r["usd"] for r in ks if r["usd"] is not None]
    p = sum(1 for r in ks if r["det_pass"])
    nc = [r["usd_no_cache"] for r in ks if r["usd_no_cache"] is not None]
    return {"usd": round(S.mean(u), 4) if u else None, "usd_no_cache": round(S.mean(nc), 4) if nc else None, "usd_per_solve": round(sum(u) / p, 4) if u and p else None, "n": len(ks), "solved": p}

def exp_tokens(ks):
    v = [os.path.getsize(Path(r["run_dir"]) / "experience.md") / 4 for r in ks if r.get("run_dir") and (Path(r["run_dir"]) / "experience.md").exists()]
    return round(S.mean(v)) if v else 0


def block(con, label, tier):
    def rows(sql):
        return [dict(r) for r in con.execute(sql)]
    w = f"label='{label}' and fresh=1 and model_ok=1 and (regime='chain' or seed=1)" + (" and lite=1" if tier == "lite" else "")
    out = {}
    rs = rows(f"select * from runs where regime='chain' and {w}")
    first = {(r["unit"], r["seed"]): r for r in rs if r["position"] == 1}
    r1 = {}
    for k in (1, 2, 3):
        ks = [r for r in rs if r["position"] == k]
        ratio = [r["tool_calls"] / first[(r["unit"], r["seed"])]["tool_calls"] for r in ks if (r["unit"], r["seed"]) in first and first[(r["unit"], r["seed"])]["tool_calls"] and r["tool_calls"] is not None]
        r1[str(k)] = {"acc": mean([r["det_pass"] for r in ks]), "tool_ratio": med(ratio), "tools": med([r["tool_calls"] for r in ks]), **cost(ks)}
    r1["chains"] = len({r["unit"] for r in rs})
    out["chains"] = r1
    rs = rows(f"select * from runs where regime='understanding' and {w}")
    q = collections.defaultdict(list)
    for r in rs:
        q[(r["unit"], r["condition"], r["arm"])].append(r)
    ev = sorted({r["unit"] for r in rs})

    def qe(e, c, m):
        ks = q.get((e, c, m))
        return mean([r["det_pass"] for r in ks]) if ks else None
    out["understanding"] = {}
    for arm in ("M1", "M1L", "M3", "M3noK", "mem0", "zep"):
        ca = "M1L" if arm == "M1L" else "M1"
        both = [e for e in ev if qe(e, "C2", arm) is not None and qe(e, "C1", ca) is not None]
        if not both:
            continue
        c1 = mean([qe(e, "C1", ca) for e in both])
        c3 = mean([qe(e, "C3", "M1") for e in both])
        use = mean([qe(e, "C2", arm) for e in both])
        lg = round(S.mean([qe(e, "C2", arm) - qe(e, "C1", ca) for e in both]), 3)
        ks = [r for e in both for r in q.get((e, "C2", arm), [])]
        out["understanding"][arm] = {"events": len(both), "cold": mean([qe(e, "C0", "M0") for e in both]), "unrelated": c1, "oracle": c3, "use": use, "lg": lg,
                                     "gap": round(lg / (c3 - c1), 3) if c3 is not None and c1 is not None and c3 - c1 > 0 else None,
                                     "neg": round(sum(1 for e in both if qe(e, "C2", arm) < qe(e, "C1", ca)) / len(both), 3), "tools": med([r["tool_calls"] for r in ks]), "exp_tokens": exp_tokens(ks), **cost(ks)}
    both = [e for e in ev if qe(e, "C3", "M1") is not None and qe(e, "C1", "M1") is not None]
    out["understanding_oracle_neg"] = round(sum(1 for e in both if qe(e, "C3", "M1") < qe(e, "C1", "M1")) / len(both), 3) if both else None
    out["understanding_cells"] = {}
    for c, m in (("C0", "M0"), ("C1", "M1"), ("C1", "M1L"), ("C2", "M1"), ("C2", "M1L"), ("C2", "M3"), ("C2", "M3noK"), ("C3", "M1")):
        ks = [r for r in rs if r["condition"] == c and r["arm"] == m]
        if ks:
            out["understanding_cells"][f"{c}.{m}"] = {"events": len({r["unit"] for r in ks}), "acc": mean([qe(e, c, m) for e in ev if qe(e, c, m) is not None]), "tools": med([r["tool_calls"] for r in ks]), "ctx0": med([r["ctx0"] for r in ks]), "exp_tokens": exp_tokens(ks), **cost(ks)}
    rs = rows(f"select * from runs where regime='revision' and {w}")
    w_all = w.replace("(regime='chain' or seed=1)", "1=1")
    rs_all = rows(f"select * from runs where regime='revision' and {w_all}")

    def joint(ks):
        g = collections.defaultdict(lambda: {"N": [], "K": []})
        for r in ks:
            if r["role"] in ("N", "K") and r["det_pass"] is not None:
                g[r["unit"]][r["role"]].append(r["det_pass"])
        return mean([int(all(x["N"]) and all(x["K"])) for x in g.values() if x["N"] and x["K"]])

    def over_seeds(ks):
        by = collections.defaultdict(list)
        for r in ks:
            by[r["seed"]].append(r)
        per = []
        for sk in by.values():
            N = [r for r in sk if r["role"] == "N"]
            K = [r for r in sk if r["role"] == "K"]
            per.append((mean([r["det_pass"] for r in N]), mean([r["recurrence"] for r in N]), mean([r["det_pass"] for r in K]), joint(sk)))
        return {k: mean([p[i] for p in per if p[i] is not None]) for i, k in enumerate(("new", "recur", "retain", "joint"))} | {"seeds": len(by)}
    out["revision"] = {}
    for b in ("B0", "B1", "B2", "B3"):
        ks = [r for r in rs if r["condition"] == b and r["arm"] in ("M1", "M3")]
        N = [r for r in ks if r["role"] == "N"]
        K = [r for r in ks if r["role"] == "K"]
        if ks:
            ka = [r for r in rs_all if r["condition"] == b and r["arm"] in ("M1", "M3")]
            out["revision"][b] = {"events": len({r["unit"] for r in ks}), **over_seeds(ka), **cost(N)}
    for a in ("M1L", "mem0", "zep"):
        ks = [r for r in rs if r["arm"] == a and r["condition"] == "B1"]
        N = [r for r in ks if r["role"] == "N"]
        K = [r for r in ks if r["role"] == "K"]
        if ks:
            out["revision"][a] = {"events": len({r["unit"] for r in ks}), "new": mean([r["det_pass"] for r in N]), "recur": mean([r["recurrence"] for r in N]), "retain": mean([r["det_pass"] for r in K]), "joint": joint(ks), **cost(N)}
    rs = rows(f"select * from runs where regime='long' and {w}")
    out["long"] = {}
    for arm in ("reset", "stateful", "systemized", "systemized_noannex", "toolprompt"):
        ks = [r for r in rs if r["arm"] == arm]
        if ks:
            seqs = {str(Path(r["run_dir"]).parent) for r in ks}
            src = [s.replace("/systemized_noannex/", "/systemized/") for s in seqs]
            out["long"][arm] = {"sequences": len({r["unit"] for r in ks}), "builds_tools": None if arm == "reset" else sum(builds_tools(s) for s in src), "heldout_acc": mean([r["det_pass"] for r in ks if r["role"] == "heldout"]), "observed_acc": mean([r["det_pass"] for r in ks if r["role"] == "observed"]),
                                "tools": med([r["tool_calls"] for r in ks]), **cost(ks), "heldout": cost([r for r in ks if r["role"] == "heldout"])}
    ref = rows(f"select * from runs where {w} and (regime='chain' or (regime='understanding' and condition='C2' and arm='M3') or (regime='revision' and condition='B2' and role in ('N', 'K')))")
    out["reference_cost"] = cost(ref)
    return out

def numbers(db, out):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    res = {}
    for (label,) in con.execute("select distinct label from runs order by 1"):
        res[label] = {"lite": block(con, label, "lite"), "full": block(con, label, "full")}
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(out, "w"), indent=1)
    print(f"{len(res)} model x harness labels -> {out}")

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["ingest", "numbers"])
    ap.add_argument("--runs", default=str(RUNS))
    ap.add_argument("--db", default=str(ROOT / "results" / "runs.sqlite"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd == "ingest":
        ingest(a.runs, a.out or a.db)
    else:
        numbers(a.db, a.out or str(ROOT / "results" / "numbers.json"))

if __name__ == "__main__":
    main()
