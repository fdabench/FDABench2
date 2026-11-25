import argparse
import json
import shutil
from pathlib import Path
from common import RUNS, Memory, label, parallel, solve
from fdabench2 import experience as X
from fdabench2.tasks import long_sequences, lite

def hash_tree(d, out):
    import hashlib
    rows = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(d)}" for p in sorted(Path(d).rglob("*")) if p.is_file()] if Path(d).is_dir() else []
    Path(out).write_text("\n".join(rows) + ("\n" if rows else ""))


ARMS = ("reset", "stateful", "systemized", "systemized_noannex", "toolprompt")

def run_sequence(harness, seq, arm, seed, out):
    out = Path(out)
    mem = Memory("M3" if arm in ("stateful", "systemized", "systemized_noannex") else "M0", out / ".state", seq["space"])
    sys_out = out.parent.parent / "systemized" / f"s{seed}"
    for i, t in enumerate(seq["tasks"], 1):
        tid, held = t["task_id"], t["role"] == "heldout"
        d = out / f"{i:02d}_{tid}"
        if arm == "systemized_noannex" and not held:
            src = sys_out / d.name
            if not (src / "record.json").exists():
                raise RuntimeError(f"{seq['sequence_id']}: run the systemized arm first (observed requests are shared)")
            if not (d / "record.json").exists():
                shutil.copytree(src, d, dirs_exist_ok=True)
                rec = json.loads((d / "record.json").read_text())
                rec.update(arm=arm, shared_from="systemized")
                (d / "record.json").write_text(json.dumps(rec, ensure_ascii=False))
            continue
        if arm == "systemized_noannex" and held and not (out / ".state" / "loaded").exists():
            ck = sys_out / ".state" / "checkpoint_observed"
            if not ck.exists():
                raise RuntimeError(f"{seq['sequence_id']}: missing systemized checkpoint {ck}")
            shutil.rmtree(out / ".state" / "memory", ignore_errors=True)
            shutil.copytree(ck / "memory", out / ".state" / "memory")
            shutil.rmtree(out / ".state" / "annex", ignore_errors=True)
            (out / ".state" / "annex").mkdir()
            (out / ".state" / "loaded").write_text("from systemized/checkpoint_observed\n")
        if arm == "systemized" and held and not (out / ".state" / "checkpoint_observed").exists():
            ck = out / ".state" / "checkpoint_observed"
            shutil.copytree(out / ".state" / "memory", ck / "memory")
            shutil.copytree(out / ".state" / "annex", ck / "annex")
        d.mkdir(parents=True, exist_ok=True)
        exp = ""
        if mem.m == "M3":
            shutil.rmtree(d / "annex", ignore_errors=True)
            shutil.copytree(out / ".state" / "annex", d / "annex")
            if (out / ".state" / "memory" / "notes.md").exists():
                shutil.copy2(out / ".state" / "memory" / "notes.md", d / "notes.md")
            hash_tree(d / "annex", d / "annex_before.sha256")
            exp = X.long_notes(out / ".state" / "memory" / "notes.md", out / ".state" / "annex")
        duties = X.TOOLS_DUTY if arm in ("systemized", "systemized_noannex", "toolprompt") else (X.NOTES_DUTY.format(run_dir=d) if arm == "stateful" else None)
        if arm == "systemized_noannex" and held:
            duties = X.TOOLS_DUTY
        solve(harness, tid, d, experience=exp, duties=duties, meta={"sequence": seq["sequence_id"], "arm": arm, "seed": seed, "position": i, "role": t["role"]})
        if mem.m == "M3":
            hash_tree(d / "annex", d / "annex_after.sha256")
            mem.learn(tid, d)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", default="codex")
    ap.add_argument("--arm", required=True, choices=ARMS)
    ap.add_argument("--seed", default="1")
    ap.add_argument("--lite", action="store_true")
    ap.add_argument("--sequences", nargs="*")
    ap.add_argument("--parallel", type=int, default=6)
    a = ap.parse_args()
    keep = set(a.sequences or []) or (set(lite()["long_sequences"]) if a.lite else None)
    jobs = []
    for s in long_sequences():
        if keep is not None and s["sequence_id"] not in keep:
            continue
        out = RUNS / label(a.harness) / "long" / s["sequence_id"] / a.arm / f"s{a.seed}"
        jobs.append(lambda s=s, out=out: run_sequence(a.harness, s, a.arm, a.seed, out))
    parallel(jobs, a.parallel)

if __name__ == "__main__":
    main()
