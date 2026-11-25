import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import re
import statistics
from pathlib import Path

import duckdb


ROOT = Path(f'{_DATA_ROOT}/us_automotive_quality_supply_chain')


def r2s_connect():
    return duckdb.connect(str(ROOT / 'output/duckdb/us_automotive_quality_supply_chain.duckdb'), read_only=True)


def r2s_package(answer, naive, context):
    def rounded(values):
        return {k: round(v, 6) if isinstance(v, float) else v for k, v in values.items()}

    answer, naive = rounded(answer), rounded(naive)
    fingerprints = {
        k: {'correct': v, 'naive': naive[k], 'tol': 0.001 if isinstance(v, float) else 0,
            'context': context}
        for k, v in answer.items() if v != naive[k]
    }
    assert fingerprints
    for fp in fingerprints.values():
        if isinstance(fp['correct'], (int, float)):
            assert abs(fp['correct'] - fp['naive']) > 3 * fp['tol']
    return {'answer': answer, 'naive': naive, 'fingerprints': fingerprints}


def r2s_complaints(role):
    with r2s_connect() as con:
        if role == 'src':
            rows = con.execute("""
                SELECT crash, number_of_injuries, raw_record_json
                FROM fact_consumer_complaint
                WHERE make = 'Toyota' AND model = 'Camry' AND model_year = '2024'
                ORDER BY odi_number
            """).fetchall()
            raw = [json.loads(r[2]) for r in rows]
            assert all((r[0] is None) == (v['crash'] is False)
                       and (r[1] is None) == (v['numberOfInjuries'] == 0)
                       for r, v in zip(rows, raw))

            def metrics(crashes, injuries):
                neither = sum(c is False and i == 0 for c, i in zip(crashes, injuries))
                return {'no_crash_reports': sum(c is False for c in crashes),
                        'no_injury_reports': sum(i == 0 for i in injuries),
                        'neither_reported': neither,
                        'routine_review_pct': 100 * neither / len(rows)}

            answer = metrics([r['crash'] for r in raw], [r['numberOfInjuries'] for r in raw])
            naive = metrics([None if r[0] is None else r[0].lower() == 'true' for r in rows],
                            [None if r[1] is None else int(r[1]) for r in rows])
        elif role == 't1':
            n, crashes, recorded = con.execute("""
                SELECT count(*), count(*) FILTER (WHERE cast(crash AS boolean)), count(crash)
                FROM fact_consumer_complaint
                WHERE make = 'Nissan' AND model = 'Rogue' AND model_year = '2024'
            """).fetchone()

            def metrics(denominator):
                rate = 100 * crashes / denominator
                return {'complaint_volume': n, 'crash_reports': crashes, 'crash_rate_pct': rate,
                        'review_queue': 'Priority review' if rate >= 5 else 'Routine review'}

            answer, naive = metrics(n), metrics(recorded)
        elif role == 't2':
            n, injured, people, recorded = con.execute("""
                SELECT count(*), count(*) FILTER (WHERE cast(number_of_injuries AS integer) > 0),
                       sum(coalesce(cast(number_of_injuries AS integer), 0)), count(number_of_injuries)
                FROM fact_consumer_complaint
                WHERE make = 'Hyundai' AND model = 'Ioniq 5' AND model_year = '2023'
            """).fetchone()

            def metrics(denominator):
                projected = 1000 * people / denominator
                return {'projected_injury_reports': 1000 * injured / denominator,
                        'projected_injured_people': projected, 'triage_reserve_usd': 400 * projected,
                        'budget_remaining_usd': 5000 - 400 * projected}

            answer, naive = metrics(n), metrics(recorded)
        else:
            raise ValueError(role)
    return r2s_package(answer, naive, 'Preserving API false and zero responses versus interpreting the projected NULLs as unknown.')


def r2s_phev(role):
    with r2s_connect() as con:
        if role == 'src':
            doc = (ROOT / 'output/documents/fueleconomy_download/fuel_web_services.visible_text.txt').read_text()
            keys = [re.search(r'(\w+) - EPA composite gasoline-electricity ' + cycle + r' MPGe for plug-in hybrid vehicles', doc).group(1)
                    for cycle in ('city', 'highway', 'combined city-highway')]
            raw_text, city, highway, combined = con.execute("""
                SELECT raw_record_json, cast(city_mpg AS double), cast(highway_mpg AS double),
                       cast(combined_mpg AS double)
                FROM fact_fuel_economy_vehicle
                WHERE model_year = '2011' AND make = 'Chevrolet' AND model = 'Volt'
            """).fetchone()
            raw = json.loads(raw_text)

            def metrics(c, h, combined_value):
                return {'cycle_gap_mpge': abs(c - h), 'composite_rating_mpge': combined_value,
                        'highway_retention_pct': 100 * h / c,
                        'stronger_cycle': 'City' if c > h else 'Highway' if h > c else 'Equal'}

            answer, naive = metrics(*(float(raw[k]) for k in keys)), metrics(city, highway, combined)
        elif role == 't1':
            rows = con.execute("""
                SELECT make || ' ' || model,
                       cast(json_extract_string(raw_record_json, '$.phevComb') AS double),
                       cast(combined_mpg AS double)
                FROM fact_fuel_economy_vehicle
                WHERE model_year = '2012' AND fuel_type_2 = 'Electricity'
                  AND make IN ('Chevrolet', 'Toyota')
                ORDER BY make, model, fuel_vehicle_id
            """).fetchall()

            def metrics(index):
                ranked = sorted(rows, key=lambda r: (-r[index], r[0]))
                return {'preferred_model': ranked[0][0],
                        'lead_mpge': ranked[0][index] - ranked[1][index],
                        'eligible_models': sum(r[index] >= 59 for r in rows), 'compared_models': len(rows)}

            answer, naive = metrics(1), metrics(2)
        elif role == 't2':
            rows = con.execute("""
                SELECT cast(json_extract_string(raw_record_json, '$.phevComb') AS double),
                       cast(combined_mpg AS double)
                FROM fact_fuel_economy_vehicle
                WHERE model_year = '2013' AND make = 'Ford' AND fuel_type_2 = 'Electricity'
                ORDER BY fuel_vehicle_id
            """).fetchall()

            def metrics(index):
                vehicles = 10 * len(rows)
                demand = sum(10 * 18000 / r[index] for r in rows)
                baseline = vehicles * 18000 / 40
                return {'fleet_vehicles': vehicles, 'equivalent_gallons_needed': demand,
                        'equivalent_gallons_saved': baseline - demand,
                        'energy_reduction_pct': 100 * (baseline - demand) / baseline}

            answer, naive = metrics(0), metrics(1)
        else:
            raise ValueError(role)
    return r2s_package(answer, naive, 'EPA composite gasoline-electricity efficiency versus the primary-fuel MPG projection.')


def r2s_fuel_cost(role):
    doc = (ROOT / 'output/documents/fueleconomy_download/fuel_web_services.visible_text.txt').read_text()
    base_miles = int(re.search(r'Annual fuel cost is based on ([\d,]+) miles', doc).group(1).replace(',', ''))
    make, year = {'src': ('BMW', '2010'), 't1': ('Ford', '2011'), 't2': ('Toyota', '2012')}[role]
    with r2s_connect() as con:
        costs = [r[0] for r in con.execute("""
            SELECT cast(annual_fuel_cost AS double) FROM fact_fuel_economy_vehicle
            WHERE make = ? AND model_year = ? ORDER BY fuel_vehicle_id
        """, [make, year]).fetchall()]
    assert costs and all(c > 0 for c in costs)
    if role == 'src':
        def metrics(basis):
            bills = [c * 10000 / basis for c in costs]
            median = statistics.median(bills)
            return {'median_owner_bill_usd': median, 'economy_saving_usd': median - min(bills),
                    'premium_extra_usd': max(bills) - median, 'catalog_configurations': len(costs)}

        answer, naive = metrics(base_miles), metrics(10000)
    elif role == 't1':
        def metrics(basis):
            total = sum(costs) * 24000 / basis
            return {'annual_fleet_fuel_usd': total, 'monthly_fuel_reserve_usd': total / 12,
                    'funding_gap_usd': total - 350000,
                    'funding_status': 'Additional funding needed' if total > 350000 else 'Within budget'}

        answer, naive = metrics(base_miles), metrics(24000)
    else:
        def metrics(basis):
            distances = [2400 * basis / c for c in costs]
            return {'mean_affordable_miles': statistics.mean(distances),
                    'minimum_affordable_miles': min(distances), 'maximum_affordable_miles': max(distances),
                    'qualifying_share_pct': 100 * sum(m >= 20000 for m in distances) / len(distances)}

        answer, naive = metrics(base_miles), metrics(20000)
    return r2s_package(answer, naive, 'EPA published annual cost mileage basis versus assuming it matches the requested driving schedule.')


def r2s_main(task_id, event_number, role):
    calculate = {1: r2s_complaints, 2: r2s_phev, 3: r2s_fuel_cost}[event_number]
    print(json.dumps({'task_id': task_id, **calculate(role)}, sort_keys=True, separators=(',', ':')))
