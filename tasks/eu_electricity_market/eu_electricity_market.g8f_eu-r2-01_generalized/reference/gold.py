import json,os,sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute_eurostat_profile
TASK_ID='eu_electricity_market.g8f_eu-r2-01_generalized'
if __name__=="__main__":
 answer,fingerprints,data_checks=compute_eurostat_profile("ES","2023","AFC")
 answer['representation_total'] = answer.pop('mixed_unit_total')
 fingerprints['representation_total'] = fingerprints.pop('mixed_unit_total')
 print(json.dumps({"task_id":TASK_ID,"answer":answer,"fingerprints":fingerprints,"data_checks":data_checks},sort_keys=True,separators=(",",":")))
