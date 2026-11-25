import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"

with duckdb.connect(DB, read_only=True) as c:
    rows = c.execute("""
        SELECT p.unit_desc, p.Value, a.Value
        FROM fact_crop_progress_weekly p
        JOIN fact_nass_annual_production a
          ON p.state_name=a.location_desc AND p.commodity_desc=a.commodity_desc AND p.year=a.year
        WHERE p.state_name='IOWA' AND p.commodity_desc='CORN'
          AND p.week_ending=DATE '2024-05-19' AND p.statisticcat_desc='PROGRESS'
          AND p.unit_desc IN ('PCT PLANTED','PCT EMERGED')
          AND a.statisticcat_desc='AREA PLANTED' AND a.unit_desc='ACRES'
          AND a.reference_period_desc='YEAR - JUN ACREAGE'
          AND a.domain_desc='TOTAL' AND a.domaincat_desc='NOT SPECIFIED'
        ORDER BY p.unit_desc
    """).fetchall()
assert len(rows)==2 and len({r[0] for r in rows})==len(rows)
progress = {unit:value for unit,value,_ in rows}
base = rows[0][2]
planted = base*progress['PCT PLANTED']/100
emerged = base*progress['PCT EMERGED']/100
answer = {'planning_acres':round(base), 'emerged_acres':round(emerged),
          'awaiting_emergence_acres':round(planted-emerged), 'awaiting_planting_acres':round(base-planted)}
fingerprints = {k:{'correct':v,'naive':None,'tol':0} for k,v in answer.items()}
fingerprints['emerged_acres']['naive'] = round(base*progress['PCT EMERGED'])
fingerprints['awaiting_emergence_acres']['naive'] = round(base*(progress['PCT PLANTED']-progress['PCT EMERGED']))
fingerprints['awaiting_planting_acres']['naive'] = round(base*(1-progress['PCT PLANTED']))

print(json.dumps({"task_id": "us_agriculture_commodities.g11w_12", "answer": answer, "fingerprints": fingerprints}, sort_keys=True))
