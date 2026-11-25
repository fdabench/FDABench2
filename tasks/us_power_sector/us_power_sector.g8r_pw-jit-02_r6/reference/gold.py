#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8r_pw_jit_02_core import compute
TASK_ID = 'us_power_sector.g8r_pw-jit-02_r6'
STATE = 'WI'
PLANT_ID = '50614'
YEAR = 2025
MONTH = 9


def _rename_result(result):
    if isinstance(result, dict):
        return {("exception_rows" if key == "sentinel_rows" else key): _rename_result(value)
                for key, value in result.items()}
    if isinstance(result, list):
        return [_rename_result(value) for value in result]
    return result

if __name__ == "__main__":
    full, fingerprints, checks = compute(STATE, PLANT_ID, YEAR, MONTH)
    answer = {k: full[k] for k in (
        "source_rows", "sentinel_rows", "total_fuel_consumption_mmbtu",
        "electricity_fuel_consumption_mmbtu", "non_electric_fuel_mmbtu", "top_fuels"
    )}
    print(json.dumps(_rename_result({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints, "data_checks": checks}), sort_keys=True, separators=(",", ":")))
