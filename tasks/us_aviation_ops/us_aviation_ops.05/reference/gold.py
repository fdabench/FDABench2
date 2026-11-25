#!/usr/bin/env python3
import os
import contextlib, io, json, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import legacy_task
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    legacy_task("us_aviation_ops.05")
obj = json.loads(buf.getvalue().strip().splitlines()[-1])
renames = {"retained_observation_values": "value_category_status", "qualified_rows_retained": "nonstandard_rows_retained"}
def translate(value):
    if isinstance(value, dict):
        return {renames.get(key, key): translate(item) for key, item in value.items()}
    if isinstance(value, list):
        return [translate(item) for item in value]
    return value
print(json.dumps(translate(obj), sort_keys=True, separators=(",", ":")))
