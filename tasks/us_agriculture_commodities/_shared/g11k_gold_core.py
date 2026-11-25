"""Runtime calculations for the batch agriculture targets."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import math
from pathlib import Path
from statistics import median

import duckdb


DB = Path(f'{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb')


def _query(sql, parameters):
    with duckdb.connect(str(DB), read_only=True) as con:
        return con.execute(sql, parameters).fetchall()


def _budget(amount, limit):
    return 'Within budget' if amount <= limit else 'Additional funding needed'


def _payload(answer, naive, context):
    fingerprints = {}
    for field, value in answer.items():
        tol = 0 if isinstance(value, str) else (0.1 if isinstance(value, int) else 0.005)
        fingerprints[field] = {'correct': value, 'naive': naive[field], 'tol': tol, 'context': context}
    return {'answer': answer, 'fingerprints': fingerprints}


def demonstration(year, state, domain, minimum_share, cost, limit):
    rows = _query('''SELECT domaincat_desc, Value
        FROM fact_nass_annual_production
        WHERE year=? AND location_desc=? AND commodity_desc='CORN'
          AND statisticcat_desc='AREA PLANTED' AND unit_desc='PCT BY SIZE GROUP'
          AND reference_period_desc='YEAR' AND domain_desc=? AND agg_level_desc='STATE'
        ORDER BY domaincat_desc''', [year, state, domain])
    assert rows and len({category for category, _ in rows}) == len(rows)
    assert all(value is not None for _, value in rows)

    def summarize(values):
        selected = [v for v in values if v >= minimum_share]
        amount = len(selected) * cost
        return {'demonstrations': len(selected), 'represented_acreage_percent': round(math.fsum(selected), 2),
                'lease_cost_usd': amount, 'budget_decision': _budget(amount, limit)}

    values = [value for _, value in rows]
    return _payload(summarize(values), summarize([max(values)]),
                    f'{year} {state} corn {domain}; naive keeps the maximum as one observation after omitting domaincat_desc from the key')


def sunbelt_credit():
    rows = _query('''SELECT location_desc, Value FROM fact_nass_annual_production
        WHERE year=? AND commodity_desc='COTTON' AND class_desc='UPLAND'
          AND location_desc IN ('ARIZONA','ARKANSAS','CALIFORNIA','GEORGIA','NEW MEXICO','TEXAS')
          AND statisticcat_desc='PRODUCTION' AND unit_desc='$'
          AND reference_period_desc='YEAR' AND agg_level_desc='STATE'
          AND domain_desc='TOTAL' AND domaincat_desc='NOT SPECIFIED'
        ORDER BY location_desc''', [2024])
    assert len(rows) == len({state for state, _ in rows}) and rows

    def summarize(values):
        typical = median(values)
        reserve = round(typical * 0.02, 2)
        return {'valued_states': len(values), 'median_production_value_usd': float(typical),
                'reserve_usd': reserve, 'budget_decision': _budget(reserve, 10_000_000)}

    return _payload(summarize([v for _, v in rows if v is not None]),
                    summarize([0.0 if v is None else v for _, v in rows]),
                    '2024 Sunbelt upland cotton credit portfolio; naive assigns zero to unavailable production values')


def winter_wheat_orders():
    rows = _query('''SELECT location_desc, Value FROM fact_nass_annual_production
        WHERE year=? AND commodity_desc='WHEAT' AND class_desc='WINTER'
          AND statisticcat_desc='PRICE RECEIVED' AND unit_desc='$ / BU'
          AND reference_period_desc='MAR' AND agg_level_desc='STATE'
          AND domain_desc='TOTAL' AND domaincat_desc='NOT SPECIFIED'
        ORDER BY location_desc''', [2024])
    assert rows and len(rows) == len({state for state, _ in rows})

    def summarize(values):
        quotes = [v for v in values if v < 5.50]
        bushels = len(quotes) * 100_000
        return {'purchase_states': len(quotes), 'contracted_bushels': bushels,
                'purchase_cost_usd': round(math.fsum(quotes) * 100_000, 2),
                'procurement_decision': 'Target met' if bushels >= 1_000_000 else 'More sourcing needed'}

    return _payload(summarize([v for _, v in rows if v is not None]),
                    summarize([0.0 if v is None else v for _, v in rows]),
                    'March 2024 winter wheat state procurement; naive makes unavailable quotes eligible as free grain')


def weekly_authorization(commodity, statistic, unit, date, fraction, direction, cost, limit):
    rows = _query('''SELECT state_name, Value FROM fact_crop_progress_weekly
        WHERE commodity_desc=? AND statisticcat_desc=? AND unit_desc=?
          AND week_ending=? AND agg_level_desc='STATE'
        ORDER BY state_name''', [commodity, statistic, unit, date])
    assert rows and len(rows) == len({state for state, _ in rows})
    assert all(value is not None for _, value in rows)

    def summarize(divisor):
        approved = sum(value / divisor >= fraction if direction == 'at_least'
                       else value / divisor < fraction for _, value in rows)
        amount = approved * cost
        return {'reporting_states': len(rows), 'approved_states': approved,
                'authorization_usd': amount, 'budget_decision': _budget(amount, limit)}

    return _payload(summarize(100), summarize(1),
                    f'{date} {commodity} {unit} state authorizations; naive compares stored readings directly with a fractional threshold')


def compute(task_id):
    suffix = task_id.split('.g11k_', 1)[1]
    if suffix == 'agr-r1-03_t1':
        return demonstration(2025, 'KANSAS', 'PLANT POPULATION', 10, 450, 2000)
    if suffix == 'agr-r1-03_t2':
        return demonstration(2024, 'INDIANA', 'ROW WIDTH', 1, 600, 1800)
    if suffix == 'agr-r1-05_t1':
        return sunbelt_credit()
    if suffix == 'agr-r1-05_t2':
        return winter_wheat_orders()
    if suffix == 'agr-r1-07_t1':
        return weekly_authorization('SOYBEANS', 'PROGRESS', 'PCT PLANTED', '2025-05-25', 0.8, 'at_least', 3500, 40000)
    if suffix == 'agr-r1-07_t2':
        return weekly_authorization('COTTON', 'CONDITION', 'PCT POOR', '2025-07-06', 0.1, 'at_least', 9000, 60000)
    if suffix == 'agr-r2-08_t1':
        return weekly_authorization('RICE', 'PROGRESS', 'PCT HARVESTED', '2023-09-03', 0.5, 'at_least', 12000, 36000)
    if suffix == 'agr-r2-08_t2':
        return weekly_authorization('SORGHUM', 'CONDITION', 'PCT GOOD', '2022-07-10', 0.4, 'below', 15000, 30000)
    raise ValueError(task_id)


def emit(task_id):
    print(json.dumps(compute(task_id), sort_keys=True))
