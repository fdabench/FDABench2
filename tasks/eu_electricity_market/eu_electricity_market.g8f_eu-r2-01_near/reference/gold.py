"""Re-run the annual-balance SQL metric and validation routine for France 2024.

The eurostat.py JSON-stat decoder preserves dimension.unit and writes each native
value into value_terajoule without conversion; raw FR__2024.json labels GWH.
"""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal
from pathlib import Path
import duckdb

TASK_ID = 'eu_electricity_market.g8f_eu-r2-01_near'
ROOT = Path(__file__).resolve().parents[1]
DB = f'{_DATA_ROOT}/eu_electricity_market/output/duckdb/eu_electricity_market.duckdb'
SQL = """ATTACH 'output/duckdb/eu_electricity_market.duckdb' AS source (READ_ONLY);
CREATE MACRO annual_energy_balance(p_country, p_year, p_flow, p_product) AS (
 SELECT SUM(TRY_CAST(value_terajoule AS DECIMAL(24,3)))
 FROM source.regulation_eurostat
 WHERE country_iso2=p_country AND year=CAST(p_year AS VARCHAR)
 AND nrg_bal=p_flow AND siec=p_product AND unit='GWH'
);
"""

def compute():
    cases = json.loads((ROOT / 'inbox/validation_cases.json').read_text())
    con = duckdb.connect(DB, read_only=True)
    scope = "country_iso2='FR' AND year='2024'"
    source_rows = con.execute('SELECT count(*) FROM regulation_eurostat WHERE '+scope).fetchone()[0]
    logical = con.execute('SELECT count(*) FROM (SELECT freq,nrg_bal,siec,geo,time FROM regulation_eurostat WHERE '+scope+' GROUP BY ALL)').fetchone()[0]
    def stable_total(extra):
        rows = con.execute('SELECT value_terajoule FROM regulation_eurostat WHERE '+scope+' AND '+extra+' ORDER BY country_iso2,year,nrg_bal,siec,unit,geo,time').fetchall()
        return sum((Decimal(v) for (v,) in rows if v is not None), Decimal('0'))
    total, mixed = stable_total("unit='GWH'"), stable_total('1=1')
    metric = duckdb.connect()
    metric.execute(SQL.replace('output/duckdb/eu_electricity_market.duckdb', DB))
    values, mixed_cases, passed, naive_passed = [], [], 0, 0
    for case in cases:
        params = [case[k] for k in ('geography','year','balance_flow','product')]
        got = metric.execute('SELECT annual_energy_balance(?,?,?,?)', params).fetchone()[0]
        raw = con.execute('''SELECT unit,value_terajoule FROM regulation_eurostat
            WHERE country_iso2=? AND year=? AND nrg_bal=? AND siec=? ORDER BY unit''',
            [params[0],str(params[1]),*params[2:]]).fetchall()
        selected = [Decimal(v) for u,v in raw if u == 'GWH' and v is not None]
        reference = sum(selected,Decimal('0')) if selected else None
        naive = sum((Decimal(v) for u,v in raw if v is not None),Decimal('0'))
        passed += got is not None and got == reference
        naive_passed += reference is not None and naive == reference
        assert got == reference and len(selected) == 1
        values.append(float(got)); mixed_cases.append(float(naive))
    answer = {'case_values_gwh': values, 'validation_count': passed,
              'logical_observations': logical, 'gwh_total': float(total)}
    fingerprints = {
        'logical_observations': {'correct': logical, 'naive': source_rows, 'tol': 0, 'context': 'France 2024 logical observations versus physical unit rows'},
        'gwh_total': {'correct': float(total), 'naive': float(mixed), 'tol': .001, 'context': 'France 2024 extract checksum, not an additive national energy total'},
        'validation_count': {'correct': passed, 'naive': naive_passed, 'tol': 0, 'context': 'SQL matches independent native-unit selection versus mixed-unit candidate'},
        'case_values_gwh': {'correct': values, 'naive': mixed_cases, 'tol': .001, 'context': 'Validation cases in inbox order'}
    }
    metric.close(); con.close()
    return {'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints,
            'cross_check': 'agree:SQL macro and independent native-unit row selection'}

if __name__ == '__main__':
    out = compute()
    if os.environ.get('A9F_ARTIFACT_ROOT'):
        dest = Path(os.environ['A9F_ARTIFACT_ROOT']) / 'submission/annual_balance'
        dest.mkdir(parents=True, exist_ok=True)
        (dest/'metric.sql').write_text(SQL)
        (dest/'validation.json').write_text(json.dumps(out['answer'],sort_keys=True)+'\n')
    print(json.dumps(out,sort_keys=True,separators=(',',':')))
