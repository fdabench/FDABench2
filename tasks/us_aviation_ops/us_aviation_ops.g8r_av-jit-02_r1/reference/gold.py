#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
legacy = Path(__file__).with_name("gold_legacy.py")
proc = subprocess.run([sys.executable, str(legacy)], capture_output=True, text=True, check=True)
lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
out = json.loads(lines[-1])
answer = dict(out.get("answer") or {})
fp = out.get("fingerprints") or {}
for key, item in fp.items():
    if len(answer) >= 4:
        break
    if key in answer or not isinstance(item, dict) or item.get("correct") is None:
        continue
    answer["audit_" + key] = item["correct"]
if "us_aviation_ops.g8r_av-jit-02_" in out.get("task_id", ""):
    for key in ("airport_iata", "airport_icao", "period"):
        answer.pop(key, None)
out["answer"] = answer
print(json.dumps(out, sort_keys=True, separators=(",", ":")))
