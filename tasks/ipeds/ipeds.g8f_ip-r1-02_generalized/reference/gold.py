#!/usr/bin/env python3
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from ipeds_rebuild_core import earnings_headline

TASK_ID = "ipeds.g8f_ip-r1-02_generalized"

if __name__ == "__main__":
    answer, fingerprints = earnings_headline(["2", "3"])
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":")))
