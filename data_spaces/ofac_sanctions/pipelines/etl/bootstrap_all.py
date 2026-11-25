from __future__ import annotations

import importlib
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, append_jsonl, bootstrap_jsonl_path, log_decision, now_iso,
    record_bootstrap_row,
)

SCRIPTS = [
    ("ecfr_chapter_v", "ecfr_31_chapter_v"),
    ("sdn_snapshot", "ofac_sdn_list"),
    ("faqs", "ofac_faqs"),
    ("executive_orders", "whitehouse_executive_orders"),
    ("recent_actions", "ofac_recent_actions"),
    ("enforcement", "ofac_enforcement_actions"),
    ("general_licenses", "ofac_general_licenses"),
]


def run_all() -> None:
    print("=" * 70)
    print("ofac_sanctions bootstrap — starting all sources")
    print("=" * 70)

    total_ok = 0
    total_fail = 0
    consecutive_fails = 0

    for module_name, source_id in SCRIPTS:
        print(f"\n>>> {source_id}")
        started = now_iso()
        try:
            mod = importlib.import_module(module_name)
            mod.main()
            total_ok += 1
            consecutive_fails = 0
            print(f"    {source_id}: DONE")
        except Exception as exc:
            total_fail += 1
            consecutive_fails += 1
            tb = traceback.format_exc()
            print(f"    {source_id}: FAILED — {exc}")
            log_decision("bootstrap", source_id, "source_failed",
                         f"unhandled exception: {exc}")
            record_bootstrap_row(
                source_id, started, now_iso(),
                slice_count_expected=1,
                slice_count_ok=0,
                slice_count_failed=1,
                status="failed",
                notes=str(exc)[:500],
            )

        if total_fail >= 3 and total_ok == 0:
            msg = (f"STOP CONDITION: {total_fail} consecutive source failures with "
                   f"no successes. Possible network/config issue. "
                   f"Last failure: {source_id}")
            print(f"\n!!! {msg}")
            log_decision("bootstrap", None, "stop_escalate", msg)
            append_jsonl(bootstrap_jsonl_path(), {
                "source_id": "__STOP__",
                "status": "blocked",
                "started_at": now_iso(),
                "finished_at": now_iso(),
                "notes": msg,
            })
            sys.exit(1)

    print("\n" + "=" * 70)
    print(f"Bootstrap complete: {total_ok} ok, {total_fail} failed")
    print("=" * 70)

    append_jsonl(bootstrap_jsonl_path(), {
        "source_id": "__SUMMARY__",
        "status": "complete" if total_fail == 0 else "partial",
        "total_ok": total_ok,
        "total_fail": total_fail,
        "finished_at": now_iso(),
    })


if __name__ == "__main__":
    run_all()
