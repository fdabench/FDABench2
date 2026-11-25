import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from rebuild_pw_core import compute_fuel
TASK_ID='us_power_sector.g8r_pw-jit-02_r4'
STATE='TX'
PLANT_ID='55313'
YEAR=2021
MONTH=1


def _rename_result(result):
    def walk(x):
        if isinstance(x, dict):
            return {("exception_rows" if k == "sentinel_rows" else k): walk(v) for k,v in x.items()}
        if isinstance(x, list): return [walk(v) for v in x]
        return x
    return walk(result)

if __name__ == '__main__':
    answer, fingerprints, checks = compute_fuel(STATE, PLANT_ID, YEAR, MONTH)
    print(json.dumps(_rename_result({'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints, 'data_checks': checks}), sort_keys=True, separators=(',', ':')))
