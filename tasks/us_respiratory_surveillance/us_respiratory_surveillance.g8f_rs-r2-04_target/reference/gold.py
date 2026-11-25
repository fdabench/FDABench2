"""Validate requested geographic meaning before authorizing measurement-day charges."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import ast
import calendar
import csv
import json
from decimal import Decimal
from pathlib import Path
import duckdb

TASK = Path(__file__).resolve().parents[1]
ROOT = Path(f'{_DATA_ROOT}/us_respiratory_surveillance')
orders = list(csv.DictReader((TASK / 'inbox/feature_orders.csv').open()))
pipeline = Path(f'{_DATA_ROOT}/us_respiratory_surveillance/pipelines/etl/noaa_weather.py')
tree = ast.parse(pipeline.read_text())
station_manifest = next(ast.literal_eval(n.value) for n in ast.walk(tree)
                        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
                        and n.target.id == 'STATIONS')
assert 'one representative station per US state' in ast.get_docstring(tree)
assert 'tenths' in ast.get_docstring(tree)
manifest_counts = {state: sum(r[0] == state for r in station_manifest)
                   for state, _, _ in station_manifest}
with duckdb.connect(str(ROOT / 'output/duckdb/us_respiratory_surveillance.duckdb'), read_only=True) as c:
    rows = c.sql("""SELECT d.state_code,f.date,f.tmax_c,f.tmin_c,f.tavg_c,f.prcp_mm
        FROM fact_weather_station_daily f JOIN dim_weather_station d USING(station_id)
        ORDER BY d.state_code,f.date""").fetchall()
columns = {'tmax_c': 2, 'tmin_c': 3, 'tavg_c': 4, 'prcp_mm': 5}
ledger = []
naive_payable = 0
for order in orders:
    records = [r for r in rows if r[0] == order['state_code'] and r[1].startswith(order['month'])]
    assert len(records) == len({r[1] for r in records})
    vals = [Decimal(r[columns[order['measurement']]]) / Decimal(10) for r in records
            if r[columns[order['measurement']]] not in (None, '')]
    year, month = map(int, order['month'].split('-'))
    expected = calendar.monthrange(year, month)[1]
    complete = Decimal(len(vals)) / expected >= Decimal(order['minimum_valid_fraction'])
    proxy = manifest_counts[order['state_code']] == 1
    compatible = order['spatial_requirement'] == 'station_proxy' and proxy
    disposition = ('spatial_mismatch' if not compatible else
                   'insufficient_measurements' if not complete else 'accepted')
    amount = len(vals) * int(order['price_per_day'])
    if complete:
        naive_payable += amount
    ledger.append(dict(feature_id=order['feature_id'], valid_days=len(vals),
                       mean_value=float(round(sum(vals) / len(vals), 6)) if vals else None,
                       disposition=disposition, payable_dollars=amount if disposition == 'accepted' else 0))
accepted = [r for r in ledger if r['disposition'] == 'accepted']
answer = dict(feature_decisions=ledger,
              payable_dollars=sum(r['payable_dollars'] for r in ledger),
              accepted_measurement_days=sum(r['valid_days'] for r in accepted),
              spatially_rejected_days=sum(r['valid_days'] for r in ledger if r['disposition'] == 'spatial_mismatch'),
              missing_measurement_days=sum(calendar.monthrange(*map(int, o['month'].split('-')))[1] - r['valid_days']
                                           for o, r in zip(orders, ledger)))
fingerprints = {
    'calendar_complete_means_spatially_valid': dict(field='payable_dollars',
        correct=answer['payable_dollars'], naive=naive_payable, tol=0,
        context='Paying calendar-complete statewide-average orders using airport proxy measurements'),
    'raw_units': dict(field='feature_decisions.0.mean_value', correct=ledger[0]['mean_value'],
        naive=float(round(sum(Decimal(r[2]) for r in rows if r[0] == orders[0]['state_code']
            and r[1].startswith(orders[0]['month']) and r[2] not in (None, '')) / ledger[0]['valid_days'], 6)), tol=1e-6,
        context='Reading temperature strings as degrees instead of tenths of a degree'),
    'rows_imply_measurements': dict(field='missing_measurement_days',
        correct=answer['missing_measurement_days'],
        naive=sum(calendar.monthrange(*map(int, o['month'].split('-')))[1] -
                  len([r for r in rows if r[0] == o['state_code'] and r[1].startswith(o['month'])]) for o in orders),
        tol=0, context='Using the presence of daily records as proof that TAVG is populated')}
print(json.dumps(dict(task_id=TASK.name, answer=answer, fingerprints=fingerprints),
                 sort_keys=True, separators=(',', ':')))
