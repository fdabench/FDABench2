import json
import sys
from pathlib import Path
from .config import task_dir, space_dir
from .grader import score_task
from .tasks import load_task, load_grading, revision

def grade(task_id, solve_dir, meta=None):
    solve_dir = Path(solve_dir)
    t = load_task(task_id)
    grading = load_grading(task_id)
    ctx = {"solve_dir": solve_dir, "reference_dir": task_dir(task_id) / "reference", "workspace": space_dir(task_id.split(".")[0])}
    rec = {"task_id": task_id, "space": task_id.split(".")[0], "type": t.get("type"), "answered": False, "det_pass": False,
           "trap_hits": [], "failures": None, "task_revision": revision(task_id), **(meta or {})}
    if grading.get("masked"):
        ap = solve_dir / "submission" / "answer.json"
        rec.update(masked=True, det_pass=None, answered=ap.exists() or (solve_dir / "answer.json").exists())
        return rec
    ap = solve_dir / "submission" / "answer.json"
    if not ap.exists():
        ap = solve_dir / "answer.json"
    if ap.exists():
        try:
            ans = json.loads(ap.read_text()).get("answer", {})
            rec["answered"] = True
            st = score_task(ans, grading, ctx)
            rec["det_pass"] = st["det_pass"]
            rec["trap_hits"] = st["trap_hits"]
            rec["failures"] = st["det_failures"][:4]
        except Exception as e:
            rec["failures"] = [f"grade error: {str(e)[:200]}"]
    return rec

def main(argv=None):
    args = list(argv if argv is not None else sys.argv[1:])
    meta = {}
    if "--meta" in args:
        i = args.index("--meta")
        for kv in args[i + 1:]:
            if "=" in kv:
                k, v = kv.split("=", 1)
                meta[k] = v
        args = args[:i]
    rec = grade(args[0], args[1], meta)
    print(json.dumps(rec, ensure_ascii=False))

if __name__ == "__main__":
    main()
