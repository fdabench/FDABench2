"""Repeat the source's annual hourly exposure extract for the 2025 instance."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import argparse
import calendar
import json
from pathlib import Path

import duckdb

TASK_ID = 'eu_electricity_market.g8f_eu-r2-03_generalized'
SCENARIO_ROOT = Path(f'{_DATA_ROOT}/eu_electricity_market')
YEAR = 2025
ARTIFACT_PATH = 'submission/de_lu_exposure_2025.parquet'
COLUMNS = ['hour_utc', 'country', 'share_pct', 'source_price_eur_mwh', 'allocated_price_eur_mwh']


def compute(artifact_output=None):
    con = duckdb.connect(str(SCENARIO_ROOT / 'output/duckdb/eu_electricity_market.duckdb'), read_only=True)
    source = con.execute('''
        SELECT ts_utc AS hour_utc, day_ahead_price_eur_mwh AS source_price_eur_mwh
        FROM fact_price_hourly
        WHERE bidding_zone_id='DE-LU' AND year=?
        ORDER BY ts_utc
    ''', [YEAR]).fetchall()
    calendar_hours = (366 if calendar.isleap(YEAR) else 365) * 24
    assert len(source) == len({r[0] for r in source}) == calendar_hours
    bridge = con.execute('''
        SELECT country_iso2, CAST(share_pct AS DOUBLE)
        FROM bridge_zone_country
        WHERE bidding_zone_id='DE-LU'
        ORDER BY country_iso2
    ''').fetchall()
    assert {r[0] for r in bridge} == {'DE', 'LU'}
    share_total = sum(share for _, share in bridge)
    rows, hourly_deltas = [], []
    for hour, price in source:
        allocations = []
        for country, share in bridge:
            allocated = None if price is None else price * share / 100.0
            rows.append((hour, country, share, price, allocated))
            if allocated is not None:
                allocations.append(allocated)
        hourly_deltas.append(None if price is None else abs(sum(allocations) - price))
    rows.sort(key=lambda r: (r[0], r[1]))
    assert len(rows) == len(source) * len(bridge)
    duplicate_keys = len(rows) - len({(r[0], r[1]) for r in rows})
    assert duplicate_keys == 0
    raw = con.execute('''
        SELECT ts_utc, MAX(day_ahead_price_eur_mwh)
        FROM prices_de_lu WHERE year=?
        GROUP BY ts_utc ORDER BY ts_utc
    ''', [YEAR]).fetchall()
    assert raw == source
    raw_count = con.execute('SELECT COUNT(*) FROM prices_de_lu WHERE year=?', [YEAR]).fetchone()[0]
    raw_total = con.execute('SELECT SUM(day_ahead_price_eur_mwh) FROM prices_de_lu WHERE year=?', [YEAR]).fetchone()[0]
    source_total = sum(price for _, price in source if price is not None)
    allocated_total = sum(r[4] for r in rows if r[4] is not None)
    country_totals = {country: sum(r[4] for r in rows if r[1] == country and r[4] is not None) for country, _ in bridge}
    answer = {
        'artifact_path': ARTIFACT_PATH,
        'allocation_balance_delta': round(abs(source_total - allocated_total), 2),
        'reconciliation_ok': abs(share_total - 100.0) < 1e-8 and all(d is not None and d < 1e-8 for d in hourly_deltas),
    }
    naive_copy_total = sum(price for _, price in source if price is not None) * len(bridge)
    fingerprints = {
        'allocation_balance_delta_unweighted': {
            'correct': answer['allocation_balance_delta'],
            'naive': round(abs(naive_copy_total - source_total), 2),
            'tol': 0.005, 'context': 'Full source price copied to each country; absolute balance residual in EUR/MWh-hours.'},
        'allocation_balance_delta_primary_only': {
            'correct': answer['allocation_balance_delta'],
            'naive': round(abs(country_totals['DE'] - source_total), 2),
            'tol': 0.005, 'context': 'Only the German weighted allocation is retained; absolute balance residual in EUR/MWh-hours.'},
        'allocation_balance_delta_physical_rows': {
            'correct': answer['allocation_balance_delta'],
            'naive': round(abs(raw_total * share_total / 100.0 - source_total), 2),
            'tol': 0.005, 'context': 'All physical prices_de_lu copies are allocated; absolute balance residual in EUR/MWh-hours.'},
        'artifact_rows': {'correct': len(rows), 'naive': raw_count * len(bridge), 'tol': 0, 'context': 'Hourly country rows versus allocation of repeated physical source rows.'},
        'allocation_checksum_eur_mwh_hours': {'correct': round(allocated_total, 2), 'naive': round(naive_copy_total, 2), 'tol': 0.005, 'context': 'Weighted allocation total versus unweighted country copies.'},
    }
    checks = {'source_logical_hours': len(source), 'source_physical_rows': raw_count,
              'artifact_rows': len(rows), 'artifact_duplicate_keys': duplicate_keys,
              'bridge_share_total_pct': share_total,
              'country_totals': {k: round(v, 4) for k, v in country_totals.items()},
              'source_checksum': round(source_total, 2),
              'max_hourly_delta': round(max(d for d in hourly_deltas if d is not None), 8)}
    if artifact_output:
        artifact_output = Path(artifact_output)
        artifact_output.parent.mkdir(parents=True, exist_ok=True)
        export = duckdb.connect()
        export.execute('CREATE TABLE allocation(hour_utc VARCHAR, country VARCHAR, share_pct DOUBLE, source_price_eur_mwh DOUBLE, allocated_price_eur_mwh DOUBLE)')
        export.executemany('INSERT INTO allocation VALUES (?, ?, ?, ?, ?)', rows)
        export.execute('COPY (SELECT * FROM allocation ORDER BY hour_utc, country) TO ? (FORMAT PARQUET)', [str(artifact_output)])
        export.close()
    con.close()
    return {'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints,
            'cross_check': 'agree:fact_price_hourly_vs_deduplicated_prices_de_lu', 'data_checks': checks}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--artifact-output')
    args = parser.parse_args()
    print(json.dumps(compute(args.artifact_output), sort_keys=True, separators=(',', ':')))
