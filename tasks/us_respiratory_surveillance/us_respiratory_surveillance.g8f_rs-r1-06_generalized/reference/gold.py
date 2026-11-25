import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import weighted_ili
answer,fingerprints=weighted_ili()
if answer.get('weighting_basis')=='acs_2024_state_population': answer['weighting_basis']='Current population vintage'
print(json.dumps({'task_id':'us_respiratory_surveillance.g8f_rs-r1-06_generalized','answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
