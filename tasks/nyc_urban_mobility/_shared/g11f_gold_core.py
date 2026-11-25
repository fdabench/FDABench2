"""Runtime reference computations for the three NYC R2 supplement facts."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import re
import subprocess

import duckdb


def r2s_dictionary(root):
    path = root / 'output/documents/regulation/tlc_data_dictionaries/data_dictionary_trip_records_yellow.pdf'
    return subprocess.run(['pdftotext', '-layout', str(path), '-'], check=True,
                          capture_output=True, text=True).stdout


def r2s_relation(root, month):
    path = root / f'output/datasets/trip_event/raw/yellow/yellow_tripdata_{month}.parquet'
    return f"read_parquet('{path}')"


def r2s_rates(con, root, role):
    text = r2s_dictionary(root)
    unknown = int(re.search(r'(\d+)\s*=\s*Null/unknown', text).group(1))
    standard = int(re.search(r'(\d+)\s*=\s*Standard rate', text).group(1))
    month = {'src': '2025-01', 't1': '2025-02', 't2': '2025-03'}[role]
    rel = r2s_relation(root, month)

    def calculate(aware):
        known = f'RatecodeID IS NOT NULL AND RatecodeID != {unknown}' if aware else 'RatecodeID IS NOT NULL'
        if role == 'src':
            row = con.execute(f'''SELECT count(*) FILTER (WHERE NOT ({known})),
                100.0*count(*) FILTER (WHERE NOT ({known}))/count(*),
                sum(cast(total_amount AS DECIMAL(18,2))) FILTER (WHERE NOT ({known})),
                avg(cast(total_amount AS DECIMAL(18,2))) FILTER (WHERE NOT ({known}))
                FROM {rel}''').fetchone()
            return dict(unresolved_records=row[0], unresolved_fraction_pct=round(row[1], 6),
                        unresolved_charges_usd=round(float(row[2]), 2),
                        unresolved_average_charge_usd=round(row[3], 6))
        if role == 't1':
            predicate = f'({known}) AND RatecodeID != {standard}'
            row = con.execute(f'''SELECT count(*) FILTER (WHERE {predicate}),
                100.0*count(*) FILTER (WHERE {predicate})/count(*),
                sum(cast(fare_amount AS DECIMAL(18,2))) FILTER (WHERE {predicate})
                FROM {rel}''').fetchone()
            return dict(rebate_rides=row[0], rebate_reach_pct=round(row[1], 6),
                        rebate_budget_usd=round(row[0]*3.0, 2), metered_fares_usd=round(float(row[2]), 2))
        row = con.execute(f'''SELECT count(*), count(*) FILTER (WHERE RatecodeID={standard}),
            100.0*count(*) FILTER (WHERE RatecodeID={standard})/count(*)
            FROM {rel} WHERE {known}''').fetchone()
        return dict(classified_trips=row[0], standard_trips=row[1], standard_share_pct=round(row[2], 6),
                    rollout_decision='Proceed' if row[2] >= 94 else 'Hold')
    return calculate(True), calculate(False)


def r2s_tips(con, root, role):
    text = r2s_dictionary(root)
    card = int(re.search(r'(\d+)\s*=\s*Credit card', text).group(1))
    cash = int(re.search(r'(\d+)\s*=\s*Cash', text).group(1))
    cash_unobserved = bool(re.search(r'Cash\s+tips are not included', text))
    if not cash_unobserved:
        raise ValueError('The shipped dictionary no longer supports the cash-tip coverage assumption')
    month = {'src': '2024-01', 't1': '2024-02', 't2': '2024-03'}[role]
    rel = r2s_relation(root, month)
    if role == 'src':
        row = con.execute(f'''SELECT count(*),sum(cast(tip_amount AS DECIMAL(18,2))),count(tip_amount)
            FROM {rel} WHERE payment_type={cash}''').fetchone()
        answer = dict(cash_trip_count=row[0], cash_tips_recorded_usd=round(float(row[1]), 2),
                      unmeasured_cash_tip_rides=row[0] if cash_unobserved else 0,
                      income_coverage='Incomplete' if cash_unobserved else 'Complete')
        missing = row[0]-row[2]
        naive = dict(answer, unmeasured_cash_tip_rides=missing,
                     income_coverage='Incomplete' if missing else 'Complete')
        return answer, naive

    airport = None
    if role == 't2':
        zones = root / 'output/datasets/geography_zone/raw/zones/taxi_zone_lookup.csv'
        airport = con.execute(f"SELECT LocationID FROM read_csv_auto('{zones}') WHERE Zone='JFK Airport'").fetchone()[0]

    def calculate(aware):
        payment = f'payment_type={card}' if aware else f'payment_type IN ({card},{cash})'
        if role == 't1':
            row = con.execute(f'''SELECT count(*),avg(cast(tip_amount AS DECIMAL(18,2))),
                count(*) FILTER (WHERE tip_amount=0),
                100.0*count(*) FILTER (WHERE tip_amount=0)/count(*)
                FROM {rel} WHERE {payment} AND total_amount>0''').fetchone()
            return dict(measurable_rides=row[0], average_gratuity_usd=round(row[1], 6),
                        no_gratuity_rides=row[2], no_gratuity_share_pct=round(row[3], 6))
        row = con.execute(f'''SELECT count(*) FILTER (WHERE tip_amount=0),
            100.0*count(*) FILTER (WHERE tip_amount=0)/count(*),
            avg(cast(total_amount AS DECIMAL(18,2))) FILTER (WHERE tip_amount=0)
            FROM {rel} WHERE {payment} AND total_amount>0 AND PULocationID={airport}''').fetchone()
        return dict(contactable_rides=row[0], contact_share_pct=round(row[1], 6),
                    outreach_cost_usd=round(row[0]*2.0, 2), average_contact_charge_usd=round(row[2], 6))
    return calculate(True), calculate(False)


def r2s_calendar(con, root, role):
    month = {'src': '2024-01', 't1': '2024-02', 't2': '2024-03'}[role]
    rel = r2s_relation(root, month)
    inside = f"tpep_pickup_datetime >= DATE '{month}-01' AND tpep_pickup_datetime < DATE '{month}-01' + INTERVAL '1 month'"
    if role == 'src':
        def profile(where):
            row = con.execute(f'''SELECT min(tpep_pickup_datetime), max(tpep_pickup_datetime),
                count(DISTINCT date_trunc('month',tpep_pickup_datetime)),
                count(DISTINCT date_trunc('year',tpep_pickup_datetime)) FROM {rel} {where}''').fetchone()
            return dict(earliest_pickup=row[0].isoformat(sep=' '), latest_pickup=row[1].isoformat(sep=' '),
                        pickup_months=row[2], pickup_years=row[3])
        return profile(''), profile(f'WHERE {inside}')

    def calculate(aware):
        where = f'WHERE {inside}' if aware else ''
        if role == 't1':
            row = con.execute(f'''SELECT count(*),count(DISTINCT cast(tpep_pickup_datetime AS DATE)),
                sum(cast(total_amount AS DECIMAL(18,2))) FROM {rel} {where}''').fetchone()
            return dict(monthly_pickups=row[0], pickups_per_active_day=round(row[0]/row[1], 6),
                        monthly_passenger_charges_usd=round(float(row[2]), 2),
                        charges_per_active_day_usd=round(float(row[2])/row[1], 6))
        row = con.execute(f'''SELECT count(DISTINCT date_trunc('hour',tpep_pickup_datetime)),
            count(DISTINCT cast(tpep_pickup_datetime AS DATE)) FROM {rel} {where}''').fetchone()
        return dict(staffed_hours=row[0], staffed_days=row[1], staffing_cost_usd=round(row[0]*4.0, 2),
                    cost_per_staffed_day_usd=round(row[0]*4.0/row[1], 6))
    return calculate(True), calculate(False)


def r2s_compute(event, role):
    root = Path(f'{_DATA_ROOT}/nyc_urban_mobility')
    con = duckdb.connect()
    con.execute('SET threads=1')
    try:
        answer, naive = {'NYC-R2S-01': r2s_rates, 'NYC-R2S-02': r2s_tips,
                         'NYC-R2S-03': r2s_calendar}[event](con, root, role)
        contexts = {
            'NYC-R2S-01': 'Naive classification accepts every non-NULL tariff code as identified.',
            'NYC-R2S-02': 'Naive tip measurement accepts cash payment records as complete gratuity observations.',
            'NYC-R2S-03': 'Naive calendar analysis assumes every pickup belongs to the named monthly filing.',
        }
        fingerprints = {}
        for field, correct in answer.items():
            tolerance = 0 if isinstance(correct, (str, int)) else 0.000001
            if field.endswith('_usd') and not field.startswith(('average_', 'unresolved_average_', 'cost_per_', 'charges_per_')):
                tolerance = 0.01
            fingerprints[field] = dict(correct=correct, naive=naive[field], tol=tolerance,
                                       context=contexts[event])
        assert any(isinstance(v['correct'], (int, float)) and
                   abs(v['correct']-v['naive']) > 3*v['tol'] for v in fingerprints.values())
        return answer, fingerprints
    finally:
        con.close()


def r2s_tips_dashboard(con, root):
    """Compute the February dashboard from all credit-card rows in the filing.

    The dashboard request defines its usable tipping sample by the payment method
    covered by K.  It does not ask for a positive-charge subset, so retain every
    credit-card row, including the small set of non-positive total amounts.
    """
    text = r2s_dictionary(root)
    card = int(re.search(r'(\d+)\s*=\s*Credit card', text).group(1))
    if not re.search(r'Cash\s+tips are not included', text):
        raise ValueError('The shipped dictionary no longer supports the cash-tip coverage assumption')
    rel = r2s_relation(root, '2024-02')
    row = con.execute(f'''SELECT count(*), avg(cast(tip_amount AS DECIMAL(18,2))),
        count(*) FILTER (WHERE tip_amount=0),
        100.0*count(*) FILTER (WHERE tip_amount=0)/count(*)
        FROM {rel} WHERE payment_type={card}''').fetchone()
    answer = dict(measurable_rides=row[0], average_gratuity_usd=round(row[1], 6),
                  no_gratuity_rides=row[2], no_gratuity_share_pct=round(row[3], 6))
    naive_row = con.execute(f'''SELECT count(*), avg(cast(tip_amount AS DECIMAL(18,2))),
        count(*) FILTER (WHERE tip_amount=0),
        100.0*count(*) FILTER (WHERE tip_amount=0)/count(*)
        FROM {rel} WHERE payment_type IN ({card}, 2)''').fetchone()
    naive = dict(measurable_rides=naive_row[0], average_gratuity_usd=round(naive_row[1], 6),
                 no_gratuity_rides=naive_row[2], no_gratuity_share_pct=round(naive_row[3], 6))
    return answer, naive
