"""Recompute loader regression evidence from the archived page-one source tables."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb

ROOT = Path(f'{_DATA_ROOT}/us_power_sector')
BASE = ROOT / 'output/datasets/generation/tables/eia923_monthly/raw_wide/page1_generation'


def compute():
    with duckdb.connect(str(ROOT / 'output/duckdb/us_power_sector.duckdb'), read_only=True) as con:
        con.execute('SET threads=1')
        raw, monthly, aliases, headers = {}, {}, {}, {}
        for year in range(2018, 2026):
            source = str(BASE / f'year={year}/*.parquet')
            cols = [r[0] for r in con.execute('DESCRIBE SELECT * FROM read_parquet(?)', [source]).fetchall()]
            headers[year] = cols
            raw[year] = con.execute('SELECT count(*) FROM read_parquet(?)', [source]).fetchone()[0]
            month_cols = [c for c in cols if c.startswith('Netgen ')]
            monthly[year] = raw[year] * len(month_cols)
            candidates = [c for c in cols if c in ('AER Fuel Type Code', 'MER Fuel Type Code')]
            assert len(candidates) == 1
            aliases[year] = candidates[0]
        cols24 = [c for c in headers[2024] if c.startswith('Netgen ')]
        cells = ','.join('"' + c + '"' for c in cols24)
        source24 = str(BASE / 'year=2024/*.parquet')
        dots, cast_first = con.execute(f"""
            WITH cells AS (SELECT unnest([{cells}]) AS v FROM read_parquet(?))
            SELECT count(*) FILTER (WHERE v='.'),
                   count(*) FILTER (WHERE cast(try_cast(v AS DOUBLE) AS VARCHAR)='.')
            FROM cells""", [source24]).fetchone()
        reserved = [c for c in headers[2025] if c.startswith('Reserved')]
        answer = {
            'normalized_rows_all_years': sum(monthly.values()),
            'period_review_rows_2024': dots,
            'reserved_header_positions_2025': len(reserved),
            'fuel_code_header_2022': aliases[2022],
        }
        counts = dict(con.execute('SELECT report_year,count(*) FROM fact_eia923_generation GROUP BY 1').fetchall())
        assert {int(y): n for y,n in counts.items()} == monthly
        fps = {
            'normalized_rows_all_years': {'field':'normalized_rows_all_years', 'correct': answer['normalized_rows_all_years'], 'naive':sum(raw.values()), 'tol':0, 'context':'Annual source rows mistaken for monthly output'},
            'period_review_rows_2024': {'field':'period_review_rows_2024', 'correct':dots, 'naive':cast_first, 'tol':0, 'context':'Marker detection after numeric casting'},
            'reserved_header_positions_2025': {'field':'reserved_header_positions_2025', 'correct':len(reserved), 'naive':len({c.split('__')[0] for c in reserved}), 'tol':0, 'context':'Repeated header names collapsed to a dictionary key'},
            'fuel_code_header_2022': {'field':'fuel_code_header_2022', 'correct':aliases[2022], 'naive':aliases[2021], 'tol':0, 'context':'Carry the previous release header into the renamed schema'},
        }
        return {'task_id':'us_power_sector.06', 'answer':answer, 'fingerprints':fps,
                'cross_check':'Raw-wide monthly expansion equals independently materialized fact partitions'}

if __name__ == '__main__':
    print(json.dumps(compute(),sort_keys=True,separators=(',',':')))
