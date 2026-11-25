import argparse
import json
from pathlib import Path
from .grade import grade

GRADED = {"task_id", "space", "type", "answered", "det_pass", "trap_hits", "failures", "task_revision", "masked", "score", "strict_pass"}


def rescore(runs):
    n = changed = 0
    for rec_path in sorted(Path(runs).rglob("record.json")):
        old = json.loads(rec_path.read_text())
        if not old.get("task_id"):
            continue
        meta = {k: v for k, v in old.items() if k not in GRADED}
        new = grade(old["task_id"], rec_path.parent, meta)
        changed += int(new.get("det_pass") != old.get("det_pass"))
        rec_path.write_text(json.dumps(new, ensure_ascii=False))
        n += 1
    return n, changed


def main(argv=None):
    ap = argparse.ArgumentParser(description="Grade every run record under a runs directory again with the current tasks. "
                                             "Maintainers set FDABENCH2_PRIVATE to grade the hidden test queries.")
    ap.add_argument("runs")
    a = ap.parse_args(argv)
    n, changed = rescore(a.runs)
    print(f"{n} records graded, {changed} with a different det_pass")


if __name__ == "__main__":
    main()
