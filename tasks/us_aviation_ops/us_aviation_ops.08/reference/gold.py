#!/usr/bin/env python3
import os
import io, json, sys, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import legacy_task
buf=io.StringIO()
with contextlib.redirect_stdout(buf):
    legacy_task("us_aviation_ops.08")
obj=json.loads(buf.getvalue().strip().splitlines()[-1])
repls=[('positive_speed_values_only', 'Usable-speed population'), ('all_model_rows', 'All model records')]
renames={"zero_speed_rows": "unavailable_speed_rows", "sentinel_share": "unavailable_speed_share"}
def walk(x):
    if isinstance(x,dict): return {renames.get(k,k):walk(v) for k,v in x.items()}
    if isinstance(x,list): return [walk(v) for v in x]
    if isinstance(x,str):
        for a,b in repls: x=x.replace(a,b)
    return x
print(json.dumps(walk(obj),sort_keys=True,separators=(",",":")))
