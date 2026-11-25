import argparse
import subprocess
from common import ROOT, RUNS, GatewayFailure, label, parallel
from fdabench2.tasks import chains, lite

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", default="codex")
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--lite", action="store_true")
    ap.add_argument("--chains", nargs="*")
    ap.add_argument("--parallel", type=int, default=4)
    a = ap.parse_args()
    keep = set(a.chains or []) or (set(lite()["chains"]) if a.lite else None)
    out = RUNS / label(a.harness) / "chains"
    jobs = []
    for c in chains():
        if keep is not None and c["chain_id"] not in keep:
            continue
        for seed in a.seeds.split(","):
            d = out / c["chain_id"] / f"s{seed}"
            if all((d / f"{i + 1:02d}_{t}" / "record.json").exists() for i, t in enumerate(c["tasks"])):
                continue

            def job(c=c, seed=seed, d=d):
                d.mkdir(parents=True, exist_ok=True)
                p = subprocess.run(["bash", str(ROOT / "harnesses" / a.harness / "chain.sh"), str(d), seed] + c["tasks"], cwd=ROOT, stdout=open(d.parent / f"s{seed}.log", "w"), stderr=subprocess.STDOUT)
                if p.returncode == 75:
                    raise GatewayFailure(c["chain_id"])
                print(c["chain_id"], f"s{seed}", "done" if p.returncode == 0 else f"exit {p.returncode}", flush=True)
            jobs.append(job)
    parallel(jobs, a.parallel)

if __name__ == "__main__":
    main()
