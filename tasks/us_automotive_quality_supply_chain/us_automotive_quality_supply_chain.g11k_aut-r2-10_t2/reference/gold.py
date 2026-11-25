import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from g11k_gold_core import make_target
def main():
    result=make_target(2022)
    print(json.dumps({"task_id":"us_automotive_quality_supply_chain.g11k_aut-r2-10_t2",**result},sort_keys=True,separators=(",",":")))
if __name__=="__main__": main()
