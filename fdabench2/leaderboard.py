import argparse
import datetime
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from .config import ROOT

BOARD = ROOT / "leaderboard"
SUBMISSIONS = BOARD / "submissions"
SITE_DATA = ROOT / "docs" / "data" / "leaderboard.json"
ID = re.compile(r"^\d{4}-\d{2}-\d{2}_[a-z0-9][a-z0-9-]*_[a-z0-9][a-z0-9.-]*__[a-z0-9][a-z0-9.-]*$")
REQUIRED = {"model": str, "harness": str, "memory": str, "team": str, "date": str, "tier": str, "label": str, "changes": str}
OPTIONAL = {"model_id": str, "agent": str, "agent_url": str, "team_url": str, "contact": str, "open_source": bool, "runs_url": str, "pr": str, "notes": str, "source": str}
METRICS = ("acc1", "acc3", "tool3", "cold", "use", "lg", "gap", "new", "recur", "retain", "joint", "acc_exp", "usd_per_solve")
SIGNED = {"lg", "gap"}


def metrics_from_numbers(block):
    c, u, r = block["chains"], block["understanding"].get("M3", {}), block["revision"].get("B2", {})
    m = {"acc1": c["1"]["acc"], "acc3": c["3"]["acc"], "tool3": c["3"]["tool_ratio"], "cold": u.get("cold"), "use": u.get("use"),
         "lg": u.get("lg"), "gap": u.get("gap"), "new": r.get("new"), "recur": r.get("recur"), "retain": r.get("retain"),
         "joint": r.get("joint"), "usd_per_solve": block["reference_cost"].get("usd_per_solve")}
    parts = (m["acc3"], m["use"], m["new"])
    m["acc_exp"] = None if None in parts else sum(parts) / 3
    return {k: None if m[k] is None else round(m[k], 4) for k in METRICS}


def score(archive, sub_id, label=None):
    from .results import ingest, numbers
    from .rescore import rescore
    sub = SUBMISSIONS / sub_id
    meta = json.loads((sub / "submission.json").read_text())
    label = label or meta["label"]
    with tempfile.TemporaryDirectory() as tmp:
        runs = Path(tmp) / "runs"
        if Path(archive).is_dir():
            shutil.copytree(Path(archive) / label, runs / label)
        else:
            with zipfile.ZipFile(archive) as z:
                for n in z.namelist():
                    p = Path(n)
                    if p.is_absolute() or ".." in p.parts or p.parts[0] != label:
                        raise SystemExit(f"unexpected path in the archive: {n}")
                z.extractall(runs)
        graded, changed = rescore(runs)
        db, out = Path(tmp) / "runs.sqlite", Path(tmp) / "numbers.json"
        ingest(str(runs), str(db))
        numbers(str(db), str(out))
        nums = json.loads(out.read_text())
        if label not in nums:
            raise SystemExit(f"no workload runs of {label} in the archive: run a tier (scripts/quickstart.sh lite) before submitting")
        block = nums[label][meta["tier"]]
    scores = {"tier": meta["tier"], "scored_at": datetime.date.today().isoformat(), "runs": graded, "metrics": metrics_from_numbers(block)}
    (sub / "scores.json").write_text(json.dumps(scores, indent=1) + "\n")
    print(f"{graded} runs graded ({changed} changed) -> {sub / 'scores.json'}")
    return scores


def problems(sub):
    out = []
    if not ID.match(sub.name):
        out.append("folder name must be <YYYY-MM-DD>_<team>_<model>__<harness> in lower case")
    p = sub / "submission.json"
    if not p.exists():
        return out + ["submission.json is missing"]
    try:
        meta = json.loads(p.read_text())
    except ValueError as e:
        return out + [f"submission.json is not valid JSON: {e}"]
    for k, t in REQUIRED.items():
        if not isinstance(meta.get(k), t) or not str(meta.get(k)).strip():
            out.append(f"submission.json: {k} is required ({t.__name__})")
    for k, v in meta.items():
        if k not in REQUIRED and k not in OPTIONAL:
            out.append(f"submission.json: unknown field {k}")
        elif k in OPTIONAL and not isinstance(v, OPTIONAL[k]):
            out.append(f"submission.json: {k} must be {OPTIONAL[k].__name__}")
    if meta.get("tier") not in ("lite", "full"):
        out.append("submission.json: tier must be lite or full")
    try:
        datetime.date.fromisoformat(meta.get("date", ""))
    except ValueError:
        out.append("submission.json: date must be YYYY-MM-DD")
    if meta.get("source") != "paper" and not (sub / "runs.zip").exists() and not meta.get("runs_url"):
        out.append("add runs.zip (scripts/quickstart.sh submit) or give runs_url")
    if (sub / "runs.zip").exists():
        with zipfile.ZipFile(sub / "runs.zip") as z:
            names = z.namelist()
        if not any(n.endswith("record.json") for n in names):
            out.append("runs.zip has no run records")
        if any(Path(n).parts[0] != meta.get("label") for n in names):
            out.append("runs.zip: every path must start with the label")
    s = sub / "scores.json"
    if s.exists():
        sc = json.loads(s.read_text())
        for k in METRICS:
            v = sc.get("metrics", {}).get(k)
            if v is not None and not isinstance(v, (int, float)):
                out.append(f"scores.json: {k} must be a number")
            elif v is not None and k not in SIGNED and k != "usd_per_solve" and not 0 <= v <= 1:
                out.append(f"scores.json: {k} must be between 0 and 1")
    return out


def validate(ids=None):
    subs = [SUBMISSIONS / i for i in ids] if ids else sorted(p for p in SUBMISSIONS.iterdir() if p.is_dir())
    bad = 0
    for sub in subs:
        for msg in problems(sub):
            print(f"{sub.name}: {msg}")
            bad += 1
    print(f"{len(subs)} submissions checked, {bad} problems")
    return bad == 0


def build(check=False):
    rows = []
    for sub in sorted(p for p in SUBMISSIONS.iterdir() if p.is_dir()):
        meta = json.loads((sub / "submission.json").read_text())
        sc = json.loads((sub / "scores.json").read_text()) if (sub / "scores.json").exists() else None
        rows.append({"id": sub.name, **{k: meta.get(k) for k in (*REQUIRED, *OPTIONAL) if meta.get(k) is not None},
                     "status": "scored" if sc else "pending", "scored_at": sc and sc.get("scored_at"),
                     "metrics": sc["metrics"] if sc else None})
    rows.sort(key=lambda r: (r["metrics"] is None, -(r["metrics"] or {}).get("acc_exp", 0) if r["metrics"] else 0, r["id"]))
    data = {"updated": max([r["scored_at"] or r["date"] for r in rows], default=None), "metrics": list(METRICS), "rows": rows}
    outputs = {SITE_DATA: json.dumps(data, indent=1, ensure_ascii=False) + "\n",
               SITE_DATA.parent / "queries.json": json.dumps(queries(), ensure_ascii=False, separators=(",", ":")) + "\n"}
    if check:
        stale = [p.name for p, text in outputs.items() if not p.exists() or p.read_text() != text]
        print("docs/data is up to date" if not stale else f"docs/data is out of date ({', '.join(stale)}): run python -m fdabench2.leaderboard build")
        return not stale
    SITE_DATA.parent.mkdir(parents=True, exist_ok=True)
    for p, text in outputs.items():
        p.write_text(text)
    print(f"{len(rows)} entries -> {SITE_DATA}; queries -> {SITE_DATA.parent / 'queries.json'}")
    return True


def queries():
    from .tasks import chains, long_sequences, understanding_events, revision_events, lite, manifest, load_task
    L, m = lite(), manifest()
    in_lite = set()
    for c in chains():
        if c["chain_id"] in L["chains"]:
            in_lite.update(c["tasks"])
    for s in long_sequences():
        if s["sequence_id"] in L["long_sequences"]:
            in_lite.update(t["task_id"] if isinstance(t, dict) else t for t in s["tasks"])
    for e in understanding_events():
        if e["event_id"] in L["understanding_events"]:
            in_lite.update([e["source"], *e["targets"]])
    for e in revision_events():
        if e["event_id"] in L["revision_events"]:
            for k in ("P", "C", "N", "K"):
                v = e.get(k) or []
                in_lite.update(v if isinstance(v, list) else [v])
    hidden = set(m.get("masked", []))
    out = []
    for tid in m["evaluated"]:
        t = load_task(tid)
        out.append({"id": tid, "space": tid.split(".")[0], "title": t.get("title", ""), "question": t.get("question", ""),
                    "scenario": m["scenario"].get(tid), "lite": tid in in_lite, "hidden": tid in hidden})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Leaderboard submissions: score (maintainers), validate, build the site data.")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("score", help="grade a submission's runs (set FDABENCH2_PRIVATE for the hidden test queries) and write scores.json")
    s.add_argument("id")
    s.add_argument("--runs", help="runs.zip or a runs directory (default: the submission's runs.zip)")
    s.add_argument("--label")
    v = sp.add_parser("validate")
    v.add_argument("ids", nargs="*")
    b = sp.add_parser("build")
    b.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "score":
        score(a.runs or SUBMISSIONS / a.id / "runs.zip", a.id, a.label)
    elif a.cmd == "validate":
        sys.exit(0 if validate(a.ids) else 1)
    else:
        sys.exit(0 if build(a.check) else 1)


if __name__ == "__main__":
    main()
