import argparse
import json
import math
import os
import subprocess
import sys
from .config import DATA_ROOT, TASKS, task_dir
from .tasks import is_masked, load_grading


def run(task_id, timeout=1800):
    space = task_id.split(".")[0]
    prog = task_dir(task_id) / "reference" / "gold.py"
    if not prog.exists():
        raise SystemExit(f"{task_id}: " + ("a hidden test query, its reference program is not released" if is_masked(task_id) else "no reference program"))
    path = [str(TASKS / space / "_shared"), str(TASKS / "_shared"), str(TASKS / space)]
    if os.environ.get("PYTHONPATH"):
        path.append(os.environ["PYTHONPATH"])
    env = {**os.environ, "DATA_ROOT": str(DATA_ROOT), "DATA_SPACE": space, "PYTHONPATH": os.pathsep.join(path)}
    r = subprocess.run([sys.executable, str(prog)], cwd=DATA_ROOT / space, env=env, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{task_id}: reference program failed\n{r.stderr[-3000:]}")
    return r.stdout


def answer_of(stdout):
    for line in reversed(stdout.strip().splitlines()):
        try:
            out = json.loads(line)
        except ValueError:
            continue
        return out.get("answer", out) if isinstance(out, dict) else out
    out = json.loads(stdout)
    return out.get("answer", out) if isinstance(out, dict) else out


def same(a, b, rtol=1e-6):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=rtol, abs_tol=1e-9)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], rtol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, rtol) for x, y in zip(a, b))
    return a == b


def check(task_id, timeout=1800):
    expected = (load_grading(task_id).get("reference") or {}).get("answer")
    got = answer_of(run(task_id, timeout))
    if isinstance(got, dict) and isinstance(expected, dict) and expected.keys() <= got.keys():
        return same({k: got[k] for k in expected}, expected), got, expected
    return expected is not None and same(got, expected), got, expected


def main():
    ap = argparse.ArgumentParser(description="Run the reference program of a released query on the data spaces under DATA_ROOT.")
    ap.add_argument("task_id")
    ap.add_argument("--check", action="store_true", help="compare the output with the reference answer in grading.json")
    ap.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args()
    if not a.check:
        sys.stdout.write(run(a.task_id, a.timeout))
        return
    ok, got, expected = check(a.task_id, a.timeout)
    print(json.dumps({"task_id": a.task_id, "match": ok, "answer": got, "expected": expected}, default=str))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
