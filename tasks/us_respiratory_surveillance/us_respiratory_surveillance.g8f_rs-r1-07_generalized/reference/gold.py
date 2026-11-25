import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import mortality
answer,fingerprints=mortality('40',False)
answer={({'table_row_count':'reported_row_total','suppressed_row_count':'withheld_row_total','observed_deaths_sum':'reported_death_total','suppressed_minimum_deaths':'lower_bound_deaths','zero_fill_undercount_max':'missing_value_gap'}.get(k,k)):v for k,v in answer.items()}
fingerprints={({'suppressed_row_count':'withheld_row_total','observed_deaths_sum':'reported_death_total','suppressed_minimum_deaths':'lower_bound_deaths','zero_fill_undercount_max':'missing_value_gap'}.get(k,k)):v for k,v in fingerprints.items()}
for _f,_v in fingerprints.items():
    if _v.get('field') in {'table_row_count','suppressed_row_count','observed_deaths_sum','suppressed_minimum_deaths','zero_fill_undercount_max'}:
        _v['field']={'table_row_count':'reported_row_total','suppressed_row_count':'withheld_row_total','observed_deaths_sum':'reported_death_total','suppressed_minimum_deaths':'lower_bound_deaths','zero_fill_undercount_max':'missing_value_gap'}[_v['field']]
if 'suppression_interpretation' in answer: answer['suppression_interpretation']={'blank_cells_represent_1_to_9_deaths':'Lower-count withholding','blank_cells_represent_10_to_19_deaths':'Mid-range withholding','blank_cells_represent_20_or_more_deaths':'Higher-count withholding'}[answer['suppression_interpretation']]
print(json.dumps({'task_id':'us_respiratory_surveillance.g8f_rs-r1-07_generalized','answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
