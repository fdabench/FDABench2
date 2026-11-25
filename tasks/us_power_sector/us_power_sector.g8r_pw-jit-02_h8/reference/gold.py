"""October plant-ledger computation using the unchanged common monthly contract."""
import json
import sys
from pathlib import Path
import duckdb
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from rebuild_pw_core import compute_fuel, DB

TASK_ID='us_power_sector.g8r_pw-jit-02_h8'
STATE='CA'
PLANT_ID='56080'
YEAR=2025
MONTH=10

def compute():
    answer, fps, checks = compute_fuel(STATE, PLANT_ID, YEAR, MONTH)
    for k,v in fps.items():
        field = {'top1_share':'top_fuels.0.share','year_month_consistency':'source_rows'}.get(k,k)
        v['field']=field
        v['correct']=answer['top_fuels'][0]['share'] if k=='top1_share' else answer[field]
    fps['electric_as_total']={'field':'total_fuel_consumption_mmbtu','correct':answer['total_fuel_consumption_mmbtu'],
        'naive':answer['electricity_fuel_consumption_mmbtu'],'tol':0,'context':'Relabel electricity-use heat as all-purpose heat'}
    with duckdb.connect(DB,read_only=True) as con:
        con.execute('SET threads=1')
        qty=con.execute('''SELECT sum(try_cast(fuel_consumed_units AS DOUBLE))
            FROM fact_eia923_fuel_consumption WHERE "Plant State"=? AND plant_id_eia=?
            AND report_year=? AND year=? AND report_month=?''',[STATE,PLANT_ID,YEAR,YEAR,MONTH]).fetchone()[0]
    fps['physical_units_as_heat']={'field':'total_fuel_consumption_mmbtu','correct':answer['total_fuel_consumption_mmbtu'],
        'naive':int(round(qty)),'tol':0,'context':'Sum heterogeneous physical fuel quantities as MMBtu'}
    return {'task_id':TASK_ID,'answer':answer,'fingerprints':fps,'data_checks':checks}


def _rename_result(result):
    def walk(x):
        if isinstance(x, dict):
            return {("exception_rows" if k == "sentinel_rows" else k): walk(v) for k,v in x.items()}
        if isinstance(x, list): return [walk(v) for v in x]
        return x
    return walk(result)

if __name__=='__main__':
    print(json.dumps(_rename_result(compute()),sort_keys=True,separators=(',',':')))
