import argparse
import os
import shutil
from common import RUNS, label, parallel, run_event
from remove_k import remove_k
from fdabench2.tasks import understanding_events, lite

def fork_without_k(e, lab, seed, out, find_model, check_model):
    src = RUNS / lab / "understanding" / e["event_id"] / "C2.M3" / f"s{seed}" / ".state"
    if not (src / "history_done").exists():
        raise SystemExit(f"{e['event_id']}: run --condition C2 --memory M3 --seed {seed} first; --remove-k edits that memory")
    state = out / ".state"
    if (state / "remove_k.json").exists():
        return
    shutil.rmtree(state, ignore_errors=True)
    shutil.copytree(src, state)
    donors = [RUNS / lab / "understanding" / o["event_id"] / "C2.M3" / f"s{seed}" / ".state" / "notes_final.md" for o in understanding_events() if o["space"] == e["space"] and o["event_id"] != e["event_id"]]
    remove_k(e["event_id"], e["knowledge"], state, [d for d in donors if d.exists()], os.environ["MODEL_BASE_URL"], os.environ["MODEL_API_KEY"], find_model, check_model)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", default="codex")
    ap.add_argument("--condition", required=True, choices=["C0", "C1", "C2", "C3"])
    ap.add_argument("--memory", required=True, choices=["M0", "M1", "M1L", "M3", "mem0", "zep"])
    ap.add_argument("--remove-k", action="store_true")
    ap.add_argument("--find-model", default="openai/gpt-5.6-sol")
    ap.add_argument("--check-model", default="openai/gpt-6-sol")
    ap.add_argument("--seed", default="1")
    ap.add_argument("--lite", action="store_true")
    ap.add_argument("--events", nargs="*")
    ap.add_argument("--parallel", type=int, default=8)
    a = ap.parse_args()
    if (a.condition == "C0") != (a.memory == "M0"):
        raise SystemExit("C0 uses M0; C1-C3 use a memory mechanism")
    if a.remove_k and (a.condition, a.memory) != ("C2", "M3"):
        raise SystemExit("--remove-k applies to C2 with M3")
    mem = a.memory + ("noK" if a.remove_k else "")
    keep = set(a.events or []) or (set(lite()["understanding_events"]) if a.lite else None)
    jobs = []
    for e in understanding_events():
        if keep is not None and e["event_id"] not in keep:
            continue
        history = {"C0": [], "C1": e["unrelated"], "C2": [e["source"]], "C3": e["unrelated"]}[a.condition]
        fact = e["knowledge"] if a.condition == "C3" else None
        out = RUNS / label(a.harness) / "understanding" / e["event_id"] / f"{a.condition}.{mem}" / f"s{a.seed}"
        meta = {"event": e["event_id"], "condition": a.condition, "memory": mem, "seed": a.seed}

        fork = out.parent.parent / f"{a.condition}.M1" / f"s{a.seed}" if a.memory == "M1L" else None

        def job(e=e, history=history, fact=fact, out=out, meta=meta, fork=fork):
            if a.remove_k:
                fork_without_k(e, label(a.harness), a.seed, out, a.find_model, a.check_model)
            run_event(a.harness, e["space"], history, e["targets"], a.memory, out, fact=fact, meta=meta, fork=fork)
        jobs.append(job)
    parallel(jobs, a.parallel)

if __name__ == "__main__":
    main()
