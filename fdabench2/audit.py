import argparse
import glob
import json
import re
import sqlite3
from pathlib import Path
from . import trace
from .config import ROOT

EXEC_EXT = (".py", ".sql", ".sh", ".R")
PARAM = re.compile(r"argparse|sys\.argv|click\.|\{\{?\s*\w+\s*\}?\}|def main\(|\$1|:param|%\(\w+\)s|\bparams?\b")
INVOKE = re.compile(r"(?:^|[;&|\s])(?:python3?|bash|sh|duckdb|Rscript|node)\s+[^;&|]*?(?:\./)?annex/(?P<f>[\w./-]+)|(?:^|[;&|\s])\./annex/(?P<g>[\w./-]+)|(?:import|from)\s+annex\.")


def served_models(d, harness):
    d = Path(d)
    if harness == "codex":
        ms = []
        for f in glob.glob(str(d / ".home/.codex/sessions/*/*/*/rollout-*.jsonl")) + glob.glob(str(d.parent / ".home/.codex/sessions/*/*/*/rollout-*.jsonl")):
            for line in open(f, errors="ignore"):
                if '"turn_context"' in line:
                    try:
                        ms.append(json.loads(line)["payload"].get("model"))
                    except Exception:
                        pass
        if not ms:
            for lg in d.glob("codex*.log"):
                m = re.search(r"model:\s*(\S+)", trace.ANSI.sub("", lg.read_text(errors="ignore")[:4000]))
                if m:
                    ms.append(m.group(1))
        return sorted(set(ms))
    if harness == "pi":
        ms = set()
        for f in glob.glob(str(d / ".pi_sessions/**/*.jsonl"), recursive=True) + glob.glob(str(d.parent / ".pi_sessions/**/*.jsonl"), recursive=True):
            for line in open(f, errors="ignore"):
                try:
                    m = (json.loads(line).get("message") or {})
                except Exception:
                    continue
                if m.get("role") == "assistant" and m.get("model"):
                    ms.add(m["model"])
        return sorted(ms)
    if harness == "hermes":
        db = d / "hermes_state" / "state.db"
        if not db.exists():
            return []
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        ms = sorted({r[0] for r in con.execute("select distinct model from sessions where model is not null")})
        con.close()
        return ms
    f = d / f"{harness}_usage.json"
    return [json.load(open(f)).get("model")] if f.exists() else []


def model_ok(d, harness, expected):
    ms = [m for m in served_models(d, harness) if m]
    return bool(ms) and all(m == expected or m.split("/")[-1] == expected.split("/")[-1] for m in ms)


def programs(sequence_dir, harness="codex"):
    rows, prev = [], {}
    for td in sorted(p for p in Path(sequence_dir).glob("[0-9][0-9]_*") if p.is_dir()):
        files = {str(p.relative_to(td / "annex")): p for p in (td / "annex").rglob("*") if p.is_file()} if (td / "annex").is_dir() else {}
        new = sorted(set(files) - set(prev))
        built = [f for f in new if f.endswith(EXEC_EXT) and PARAM.search(files[f].read_text(errors="replace"))]
        invoked = set()
        for c in trace.commands(td, harness):
            for m in INVOKE.finditer(c):
                f = m.group("f") or m.group("g")
                if f and any(f.endswith(x) or x.endswith(f) for x in prev):
                    invoked.add(f)
        before = dict(l.split("  ", 1)[::-1] for l in (td / "annex_before.sha256").read_text().splitlines() if "  " in l) if (td / "annex_before.sha256").exists() else {}
        after = dict(l.split("  ", 1)[::-1] for l in (td / "annex_after.sha256").read_text().splitlines() if "  " in l) if (td / "annex_after.sha256").exists() else {}
        rec = json.load(open(td / "record.json")) if (td / "record.json").exists() else {}
        rows.append({"request": td.name, "role": rec.get("role"), "annex_files": len(files), "built": built, "invoked": sorted(invoked),
                     "rewritten": sorted(f for f in before if f in after and before[f] != after[f]), "det_pass": rec.get("det_pass")})
        prev = files
    return rows


def builds_tools(sequence_dir):
    state = Path(sequence_dir) / ".state" / "annex"
    return any(p.is_file() and "__pycache__" not in p.parts and p.name.endswith(EXEC_EXT) and PARAM.search(p.read_text(errors="replace"))
               for p in state.rglob("*")) if state.is_dir() else False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["models", "programs"])
    ap.add_argument("--runs", default=str(ROOT / "runs"))
    ap.add_argument("--label")
    a = ap.parse_args(argv)
    if a.cmd == "models":
        bad = []
        for rec in glob.glob(f"{a.runs}/*/**/record.json", recursive=True):
            r = json.load(open(rec))
            if r.get("model") and r.get("harness") and not model_ok(Path(rec).parent, r["harness"], r["model"]):
                bad.append((rec, served_models(Path(rec).parent, r["harness"])))
        print(json.dumps({"runs_not_served_by_the_stated_model": len(bad), "examples": bad[:20]}, indent=1))
    else:
        out = {}
        for seq in glob.glob(f"{a.runs}/{a.label or '*'}/long/*/*/s*"):
            out[seq] = {"builds_tools": builds_tools(seq), "requests": programs(seq)}
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
