"""Runtime reference calculations for the three respiratory R2 supplements."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import re
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from statistics import median

import duckdb
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = Path(_DATA_ROOT) / 'us_respiratory_surveillance/output'
METHODS = OUTPUT / 'documents/methodology/respiratory_data_methodology/raw'
SPACE = 'us_respiratory_surveillance'


def _r2s_number(value):
    return round(float(value), 6)


def _r2s_document(name):
    return BeautifulSoup((METHODS / name).read_text(), 'html.parser').get_text(' ', strip=True)


def _r2s_rain(con, role):
    text = (METHODS / 'ghcnd_readme.txt').read_text()
    unit = re.search(r'PRCP\s*=\s*Precipitation \(([^)]+)\)', text).group(1)
    scale = {'tenths of mm': Decimal('10')}[unit]
    station, start, end = {
        'src': ('USW00013876', '2023-01-01', '2023-01-31'),
        't1': ('USW00024229', '2024-01-01', '2024-12-31'),
        't2': ('USW00012839', '2025-01-01', '2025-12-31'),
    }[role]
    rows = con.execute('''SELECT date, prcp_mm FROM fact_weather_station_daily
        WHERE station_id = ? AND date BETWEEN ? AND ? ORDER BY date''',
        [station, start, end]).fetchall()
    assert rows and all(v is not None for _, v in rows)
    raw = [Decimal(v) for _, v in rows]
    assert min(raw) >= 0
    if role == 'src':
        path = OUTPUT / 'datasets/weather/raw/noaa_ghcnd_state_weekly/all_stations_2023.csv'
        with path.open() as f:
            archived = {r['DATE']: Decimal(r['PRCP'].strip()) for r in csv.DictReader(f)
                        if r['STATION'] == station and start <= r['DATE'] <= end}
        assert dict(zip((d for d, _ in rows), raw)) == archived

    def calculate(values):
        if role == 'src':
            wet = [v for v in values if v > 0]
            return {'wet_day_mean_mm': _r2s_number(sum(wet) / len(wet)),
                    'wet_day_median_mm': _r2s_number(median(wet)),
                    'month_rainfall_mm': _r2s_number(sum(values)),
                    'measurable_rain_days': len(wet)}
        if role == 't1':
            heavy = [v for v in values if v >= Decimal('10')]
            return {'rain_delay_days': len(heavy),
                    'rain_delay_pct': _r2s_number(Decimal(100) * len(heavy) / len(values)),
                    'below_trigger_days': len(values) - len(heavy),
                    'observation_days': len(values)}
        liters = [v * Decimal('250') for v in values]
        return {'annual_capture_liters': _r2s_number(sum(liters)),
                'daily_average_liters': _r2s_number(sum(liters) / len(liters)),
                'largest_daily_inflow_liters': _r2s_number(max(liters)),
                'overflow_days': sum(v > Decimal('5000') for v in liters)}

    return calculate([v / scale for v in raw]), calculate(raw), (
        'Reading the stored precipitation numbers as millimetres without converting the GHCN scale')


def _r2s_new_york(con, role):
    doc = _r2s_document('nchs_pi_mortality_methodology.html')
    assert 'New York state estimates exclude New York City.' in doc
    low, high = {'src': (1, 13), 't1': (14, 26), 't2': (27, 39)}[role]
    rows = con.execute('''SELECT CAST(mmwr_week AS INTEGER) AS week,
        SUM(CASE WHEN state_code = 'US' THEN CAST(total_deaths AS BIGINT) ELSE 0 END),
        SUM(CASE WHEN state_code != 'US' THEN CAST(total_deaths AS BIGINT) ELSE 0 END),
        SUM(CASE WHEN state_code = '36' THEN CAST(total_deaths AS BIGINT) ELSE 0 END),
        SUM(CASE WHEN state_code = '12' THEN CAST(total_deaths AS BIGINT) ELSE 0 END),
        COUNT(*), COUNT(total_deaths)
        FROM fact_pi_mortality_weekly_state
        WHERE CAST(mmwr_year AS INTEGER) = 2023 AND age_group_code = 'All Ages'
        AND CAST(mmwr_week AS INTEGER) BETWEEN ? AND ? GROUP BY 1 ORDER BY 1''',
        [low, high]).fetchall()
    assert len(rows) == high - low + 1
    assert all(n == present and n == 52 for *_, n, present in rows)
    national = [r[1] for r in rows]
    city = [r[1] - r[2] for r in rows]
    rest = [r[3] for r in rows]
    statewide = [a + b for a, b in zip(city, rest)]
    if role == 'src':
        paths = sorted((OUTPUT / 'datasets/mortality/raw/cdc_nchs_pi_mortality_state').glob('page_*.json'))
        archived = {int(r['mmwrweek']): int(r['total_deaths'])
                    for path in paths for r in json.loads(path.read_text())
                    if r['jurisdiction'] == 'New York City' and r['age_group'] == 'All Ages'
                    and r['mmwryear'] == '2023' and low <= int(r['mmwrweek']) <= high}
        assert [archived[r[0]] for r in rows] == city
        city = [archived[r[0]] for r in rows]
        statewide = [a + b for a, b in zip(city, rest)]

    def calculate(values, city_values):
        if role == 'src':
            return {'city_deaths': sum(city_values), 'rest_of_state_deaths': sum(rest),
                    'city_share_pct': _r2s_number(Decimal(100) * sum(city_values) / sum(values)),
                    'statewide_to_rest_ratio': _r2s_number(Decimal(sum(values)) / sum(rest))}
        if role == 't1':
            return {'new_york_total': sum(values),
                    'national_share_pct': _r2s_number(Decimal(100) * sum(values) / sum(national)),
                    'weekly_average': _r2s_number(Decimal(sum(values)) / len(values)),
                    'new_york_to_florida_ratio': _r2s_number(Decimal(sum(values)) / sum(r[4] for r in rows))}
        peak = max(values)
        return {'busiest_week': next(r[0] for r, v in zip(rows, values) if v == peak),
                'peak_deaths': peak, 'peak_capacity_margin': peak - 3000,
                'weeks_above_capacity': sum(v > 3000 for v in values)}

    return calculate(statewide, city), calculate(rest, [v - v for v in city]), (
        'Using the New York jurisdiction row as if its geographical coverage were statewide')


def _r2s_suppression(con, role):
    doc = _r2s_document('nchs_pi_mortality_methodology.html')
    limits = re.search(r'Empty data cells represent death counts between (\d+)-(\d+) that have been\s+suppressed', doc)
    assert limits
    lower, upper = map(int, limits.groups())
    state, start, stop = {'src': ('50', 1, 13), 't1': ('56', 14, 26), 't2': ('23', 1, 26)}[role]
    rows = con.execute('''SELECT CAST(mmwr_week AS INTEGER), influenza_deaths, total_deaths
        FROM fact_pi_mortality_weekly_state WHERE state_code = ?
        AND CAST(mmwr_year AS INTEGER) = 2023 AND age_group_code = 'All Ages'
        AND CAST(mmwr_week AS INTEGER) BETWEEN ? AND ? ORDER BY CAST(mmwr_week AS INTEGER)''',
        [state, start, stop]).fetchall()
    assert len(rows) == stop - start + 1 and all(r[2] is not None for r in rows)

    def calculate(missing_low, missing_high):
        bounds = [(int(v), int(v)) if v is not None else (missing_low, missing_high)
                  for _, v, _ in rows]
        if role == 'src':
            positive = [a > 0 for a, _ in bounds]
            def longest(flag):
                return max((sum(1 for _ in group) for key, group in groupby(positive) if key == flag), default=0)
            return {'weeks_with_deaths': [r[0] for r, flag in zip(rows, positive) if flag],
                    'weeks_without_deaths': [r[0] for r, flag in zip(rows, positive) if not flag],
                    'longest_active_run': longest(True), 'longest_zero_run': longest(False)}
        if role == 't1':
            lo, hi = sum(a for a, _ in bounds), sum(b for _, b in bounds)
            denominator = sum(int(r[2]) for r in rows)
            return {'death_total_floor': lo, 'death_total_ceiling': hi,
                    'burden_floor_pct': _r2s_number(Decimal(100) * lo / denominator),
                    'burden_ceiling_pct': _r2s_number(Decimal(100) * hi / denominator)}
        definite = sum(Decimal(100) * a / int(r[2]) >= Decimal('0.5') for r, (a, b) in zip(rows, bounds))
        ruled_out = sum(Decimal(100) * b / int(r[2]) < Decimal('0.5') for r, (a, b) in zip(rows, bounds))
        return {'definite_threshold_weeks': definite, 'ruled_out_weeks': ruled_out,
                'unresolved_weeks': len(rows) - definite - ruled_out,
                'definite_pct': _r2s_number(Decimal(100) * definite / len(rows))}

    return calculate(lower, upper), calculate(0, 0), (
        'Replacing confidential blank death counts with zero')


def r2s_compute(task_id):
    match = re.fullmatch(re.escape(SPACE) + r'\.g11f_rs_r2s_(0[123])_(src|t1|t2)', task_id)
    if not match:
        raise ValueError(task_id)
    event, role = match.groups()
    with duckdb.connect(str(OUTPUT / 'duckdb' / (SPACE + '.duckdb')), read_only=True) as con:
        answer, naive, context = {'01': _r2s_rain, '02': _r2s_new_york, '03': _r2s_suppression}[event](con, role)
    fingerprints = {}
    for field, correct in answer.items():
        if correct != naive[field]:
            tol = 0.000001 if isinstance(correct, float) else 0
            fingerprints[field] = {'correct': correct, 'naive': naive[field], 'tol': tol, 'context': context}
    assert fingerprints
    return {'task_id': task_id, 'answer': answer, 'fingerprints': fingerprints}
