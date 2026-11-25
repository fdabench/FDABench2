from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

SCENARIO_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_ID = "eu_electricity_market"


def _run(name: str) -> None:
    print(f"\n=== {name} ===")
    rc = subprocess.run(
        [sys.executable, "-u", str(SCENARIO_ROOT / "scripts" / name)],
        cwd=str(SCENARIO_ROOT / "scripts"),
    ).returncode
    if rc != 0:
        print(f"WARN: {name} exited {rc}")


def update_timestamps() -> None:
    now = datetime.now(timezone.utc).isoformat()

    sources_path = SCENARIO_ROOT / "sources.yaml"
    data = yaml.safe_load(sources_path.read_text())
    sources = data.get("sources") or []
    for s in sources:
        if s.get("implementation_status") == "skipped":
            continue
        layer = s.get("layer")
        manifest = SCENARIO_ROOT / "output" / "datasets" / layer / "_manifest.jsonl"
        if not manifest.exists():
            continue
        has_ok = False
        for line in manifest.read_text().splitlines():
            if not line.strip(): continue
            try:
                import json
                r = json.loads(line)
            except Exception:
                continue
            if r.get("source_id") == s.get("id") and r.get("status") == "ok":
                has_ok = True
                break
        if has_ok:
            s.setdefault("time_scope", {})["last_extracted"] = now
            if s.get("implementation_status") in {"planned", "partial"}:
                s["implementation_status"] = "implemented"
    sources_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))

    scenario_path = SCENARIO_ROOT / "scenario.yaml"
    scenario = yaml.safe_load(scenario_path.read_text())
    scenario.setdefault("time_scope", {})["last_extracted"] = now
    scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False, allow_unicode=True))

    print(f"updated last_extracted={now} on sources.yaml + scenario.yaml")


def main() -> None:
    _run("rebuild_tables.py")
    _run("build_dims.py")
    _run("build_sqlite.py")
    update_timestamps()
    print("\n=== review (skill scripts/review.py) ===")
    env = dict(os.environ)
    env["DATA_ROOT"] = str(SCENARIO_ROOT.parent)
    rc = subprocess.run(
        [sys.executable, "-m", "EnvSkills.skills.datacollect.scripts.review", SCENARIO_ID],
        cwd=str(SCENARIO_ROOT.parent.parent),
        env=env,
    ).returncode
    print(f"review exit code: {rc} (0 = COMPLETE, 1 = INCOMPLETE)")


if __name__ == "__main__":
    main()
