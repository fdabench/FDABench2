import argparse
import json
import zipfile
from pathlib import Path
from .config import RUNS
from .tasks import manifest

SKIP_NAMES = {".pysite", ".pywrap", ".tmp", ".hosts", ".resolv.conf", "__pycache__", "inbox"}
MAX_BYTES = 50 * 1024 * 1024


def keep(rel):
    parts = rel.parts
    if any(p in SKIP_NAMES for p in parts):
        return False
    for i, p in enumerate(parts[:-1]):
        if p.startswith("adapter") and i > 0 and parts[i - 1] == ".state":
            return parts[-1] == "usage.jsonl"
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pack every run of a label (answers, records, costs and agent logs) for scoring on the leaderboard.")
    ap.add_argument("label")
    ap.add_argument("--runs", default=str(RUNS))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    masked = set(manifest().get("masked", []))
    root = Path(a.runs) / a.label
    if not root.is_dir():
        raise SystemExit(f"no runs under {root}")
    out = Path(a.out or f"{a.label}_submission.zip")
    runs = hidden = 0
    skipped = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if not f.is_file() or not keep(f.relative_to(root)):
                continue
            if f.stat().st_size > MAX_BYTES:
                skipped.append(str(f.relative_to(root)))
                continue
            z.write(f, str(f.relative_to(root.parent)))
            if f.name == "record.json":
                runs += 1
                hidden += int(json.loads(f.read_text()).get("task_id") in masked)
    print(f"{runs} runs ({hidden} on hidden test queries) -> {out}")
    for s in skipped:
        print(f"  skipped (over 50 MB): {s}")


if __name__ == "__main__":
    main()
