import os,json,sys
os.environ.setdefault("DATA_SPACE","eu_electricity_market")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
from g11v_gold_core import compute
answer=compute("P1")
fingerprints=json.load(open(os.path.join(os.path.dirname(__file__),"fingerprints.json")))
print(json.dumps({"task_id":"eu_electricity_market.g11v_eu_it_rev_01_p1","answer":answer,"fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
