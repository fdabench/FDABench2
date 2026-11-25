#!/usr/bin/env python3
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_pw_six_core import fuel_close


def _rename_result(result):
    def walk(x):
        if isinstance(x, dict):
            return {("exception_rows" if k == "sentinel_rows" else k): walk(v) for k,v in x.items()}
        if isinstance(x, list): return [walk(v) for v in x]
        return x
    return walk(result)

if __name__ == "__main__":
    print(json.dumps(_rename_result(dict(task_id='us_power_sector.g8r_pw-jit-02_r5', **fuel_close('OH', '99999', 2024, 4, detail=True))),sort_keys=True,separators=(',',':')))
