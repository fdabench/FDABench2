import argparse
from common import RUNS, label, parallel, run_event
from fdabench2.tasks import revision_events, lite

DEFAULT_MEMORY = {"B0": "M1", "B1": "M1", "B2": "M3", "B3": "M1"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", default="codex")
    ap.add_argument("--branch", required=True, choices=["B0", "B1", "B2", "B3"])
    ap.add_argument("--memory", choices=["M1", "M1L", "M3", "mem0", "zep"])
    ap.add_argument("--seed", default="1")
    ap.add_argument("--lite", action="store_true")
    ap.add_argument("--events", nargs="*")
    ap.add_argument("--parallel", type=int, default=6)
    a = ap.parse_args()
    memory = a.memory or DEFAULT_MEMORY[a.branch]
    keep = set(a.events or []) or (set(lite()["revision_events"]) if a.lite else None)
    jobs = []
    for e in revision_events():
        if keep is not None and e["event_id"] not in keep:
            continue
        change = [e["C"]] if a.branch in ("B1", "B2") else []
        fact = e["new_rule"] if a.branch == "B3" else None
        root = RUNS / label(a.harness) / "revision"
        pre = root / f"{e['event_id']}.pre" / memory / f"s{a.seed}"
        out = root / f"{e['event_id']}.{a.branch}" / memory / f"s{a.seed}"
        meta = {"event": e["event_id"], "branch": a.branch, "memory": memory, "seed": a.seed}

        m1_pre, m1_out = root / f"{e['event_id']}.pre" / "M1" / f"s{a.seed}", root / f"{e['event_id']}.{a.branch}" / "M1" / f"s{a.seed}"

        def job(e=e, change=change, fact=fact, pre=pre, out=out, meta=meta, m1_pre=m1_pre, m1_out=m1_out):
            if memory == "M1L" and (m1_out / ".state" / "history_done").exists():
                run_event(a.harness, e["space"], change, list(e["N"]) + [e["K"]], memory, out, fact=fact, meta=meta, fork=m1_out, log_roots=[m1_pre])
                return
            run_event(a.harness, e["space"], list(e["P"]), [], memory, pre, meta=dict(meta, branch="pre"))
            run_event(a.harness, e["space"], change, list(e["N"]) + [e["K"]], memory, out, fact=fact, meta=meta, base=pre / ".state", log_roots=[pre])
        jobs.append(job)
    parallel(jobs, a.parallel)

if __name__ == "__main__":
    main()
