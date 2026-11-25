"""June provider coverage, with independently computed counterfactuals."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
import subprocess
from pathlib import Path

import duckdb


def compute():
    root = Path(f'{_DATA_ROOT}/nyc_urban_mobility/output')
    dictionary = root / 'documents/regulation/tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf'
    text = subprocess.check_output(['pdftotext', '-layout', str(dictionary), '-'], text=True)
    vendor_section = text.split('tpep_pickup_datetime')[0]
    labels = {
        int(code): re.sub(r',?\s+(?:LLC|Inc)$', '', name.strip())
        for code, name in re.findall(r'(\d+)\s*=\s*([^\n]+)', vendor_section)
    }
    if not labels:
        raise ValueError('No provider definitions found in yellow dictionary')
    with duckdb.connect() as con:
        trips = root / 'datasets/trip_event/raw/yellow/yellow_tripdata_2023-06.parquet'
        zones = root / 'datasets/collected/tables/dim_taxi_zone/dim_taxi_zone.parquet'
        con.read_parquet(str(trips)).create_view('yellow_tripdata')
        con.read_parquet(str(zones)).create_view('dim_taxi_zone')
        assert con.sql('SELECT count(*)=count(DISTINCT locationid) FROM dim_taxi_zone').fetchone()[0]
        con.sql("""CREATE TEMP VIEW pickup_rows AS
            SELECT t.VendorID, coalesce(z.borough, 'unknown') AS borough
            FROM yellow_tripdata t LEFT JOIN dim_taxi_zone z
              ON t.PULocationID=z.locationid""")
        total = con.sql('SELECT count(*) FROM yellow_tripdata').fetchone()[0]
        grouped = con.sql("""SELECT VendorID, count(*),
            count(*) FILTER (WHERE borough='Manhattan')
            FROM pickup_rows GROUP BY VendorID ORDER BY VendorID NULLS LAST""").fetchall()
        providers = [
            {'vendor_id': v, 'provider_name': labels.get(v, 'missing' if v is None else 'unmapped'),
             'trip_rows': n, 'Manhattan_pickups': m, 'monthly_share': round(n / total, 6)}
            for v, n, m in grouped
        ]
        boroughs = [{'borough': b, 'trip_rows': n} for b, n in con.sql(
            'SELECT borough, count(*) FROM pickup_rows GROUP BY borough ORDER BY borough'
        ).fetchall()]
        manhattan = sum(p['Manhattan_pickups'] for p in providers)
        answer = {'providers': providers, 'total_rows': total,
                  'manhattan_pickups_total': manhattan, 'pickup_boroughs': boroughs}
        legacy = [p for p in providers if p['vendor_id'] in (1, 2)]
        legacy_total = con.sql('SELECT count(*) FROM yellow_tripdata WHERE VendorID IN (1,2)').fetchone()[0]
        dropoff_manhattan = con.sql("""SELECT count(*) FROM yellow_tripdata t
            JOIN dim_taxi_zone z ON t.DOLocationID=z.locationid
            WHERE z.borough='Manhattan'""").fetchone()[0]
        fingerprints = {
            'providers': {'correct': providers, 'naive': legacy, 'tol': 0,
                          'context': 'Legacy provider roster drops observed nonlegacy IDs.'},
            'total_rows': {'correct': total, 'naive': legacy_total, 'tol': 0,
                           'context': 'Legacy-only coverage understates the monthly denominator.'},
            'manhattan_pickups_total': {'correct': manhattan, 'naive': dropoff_manhattan, 'tol': 0,
                                       'context': 'Dropoff geography substituted for pickup geography.'},
        }
        assert all(f['correct'] != f['naive'] for f in fingerprints.values())
        assert sum(b['trip_rows'] for b in boroughs) == total
        return answer, fingerprints


if __name__ == '__main__':
    answer, fingerprints = compute()
    print(json.dumps({'task_id': 'nyc_urban_mobility.g8f_nyc-r1-12_generalized',
                      'answer': answer, 'fingerprints': fingerprints},
                     ensure_ascii=False, sort_keys=True, separators=(',', ':')))
