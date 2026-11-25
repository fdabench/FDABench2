#!/usr/bin/env python3
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from ipeds_rebuild_core import jurisdiction_exposure_slice

TASK_ID = "ipeds.g8f_ip-r1-12_generalized"

if __name__ == "__main__":
    answer, fingerprints = jurisdiction_exposure_slice(["2", "3"])
    answer['earnings_summary'] = answer.pop('median_earnings')
    answer['population_rows'] = answer.pop('other_jurisdiction_rows')
    answer['population_numeric'] = answer.pop('other_jurisdiction_numeric')
    for row in answer.get('state_coverage', []):
        if 'median_earnings' in row: row['earnings_summary'] = row.pop('median_earnings')
    for fp in fingerprints.values():
        if fp.get('field') == 'median_earnings': fp['field'] = 'earnings_summary'
        elif fp.get('field') == 'other_jurisdiction_rows': fp['field'] = 'population_rows'
        elif fp.get('field') == 'other_jurisdiction_numeric': fp['field'] = 'population_numeric'
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":")))
