#!/usr/bin/env python3
import os
import io, json, sys, contextlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g9s_gold_core import legacy_task
buf=io.StringIO()
with contextlib.redirect_stdout(buf):
    legacy_task("us_aviation_ops.01")
obj=json.loads(buf.getvalue().strip().splitlines()[-1])
repls=[('reporting_carrier_nonstop_domestic_flight', 'Reported flight record'), ('airport_day', 'Airport-day summary'), ('calendar_year_partition', 'Selected annual view'), ('complete_source', 'Complete extract')]
def walk(x):
    if isinstance(x,dict): return {k:walk(v) for k,v in x.items()}
    if isinstance(x,list): return [walk(v) for v in x]
    if isinstance(x,str):
        for a,b in repls: x=x.replace(a,b)
    return x
print(json.dumps(walk(obj),sort_keys=True,separators=(",",":")))
