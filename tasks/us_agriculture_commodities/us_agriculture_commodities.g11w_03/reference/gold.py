import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"

with duckdb.connect(DB, read_only=True) as c:
    rows = c.execute("""
        WITH production AS (
            SELECT reference_period_desc, Value, commodity_desc, year, location_desc
            FROM fact_nass_annual_production
            WHERE commodity_desc='CORN' AND year=2022 AND location_desc='US TOTAL'
              AND agg_level_desc='NATIONAL' AND statisticcat_desc='PRODUCTION'
              AND unit_desc='BU' AND domain_desc='TOTAL' AND domaincat_desc='NOT SPECIFIED'
        ), price AS (
            SELECT commodity_desc, year, location_desc, Value AS price
            FROM fact_nass_annual_prices
            WHERE reference_period_desc='MARKETING YEAR' AND statisticcat_desc='PRICE RECEIVED'
              AND unit_desc='$ / BU' AND domain_desc='TOTAL' AND domaincat_desc='NOT SPECIFIED'
              AND agg_level_desc='NATIONAL'
        )
        SELECT p.reference_period_desc, p.Value, a.Value, v.price
        FROM production p
        JOIN production a ON a.reference_period_desc='YEAR'
        JOIN price v ON p.commodity_desc=v.commodity_desc AND p.year=v.year AND p.location_desc=v.location_desc
        WHERE p.reference_period_desc LIKE 'YEAR - % FORECAST'
    """).fetchall()
assert rows
months = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
rows.sort(key=lambda r: months.index(r[0].split()[2]))
assert len({r[0] for r in rows}) == len(rows)
errors = [(r[0].split()[2], (r[1]-r[2])*r[3]) for r in rows]
answer = {
    'forecast_errors': [{'forecast_month':m, 'error_dollars':round(v,2)} for m,v in errors],
    'mean_absolute_error_dollars': round(sum(abs(v) for _,v in errors)/len(errors),2),
    'latest_error_dollars': round(errors[-1][1],2),
    'worst_forecast_month': max(errors, key=lambda x:abs(x[1]))[0],
    'forecast_count': len(errors),
}
pooled = rows[0][2] + sum(r[1] for r in rows)
naive_errors = [(r[1]-pooled)*r[3] for r in rows]
fingerprints = {k:{'correct':v,'naive':None,'tol':0} for k,v in answer.items()}
fingerprints['mean_absolute_error_dollars']['naive'] = round(sum(abs(v) for v in naive_errors)/len(naive_errors),2)
fingerprints['latest_error_dollars']['naive'] = round(naive_errors[-1],2)

print(json.dumps({"task_id": "us_agriculture_commodities.g11w_03", "answer": answer, "fingerprints": fingerprints}, sort_keys=True))
