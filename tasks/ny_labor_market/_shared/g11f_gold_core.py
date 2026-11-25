"""Runtime references for the three NYL R2 supplement facts."""
import csv
import math
from pathlib import Path
import re
import subprocess

import duckdb

from sources import src


def nyl_r2s_path(relative):
    return src(relative, 'ny_labor_market')


def nyl_r2s_result(answer, naive, context):
    fingerprints = {}
    for field, value in answer.items():
        if value != naive[field]:
            tol = 0.01 if isinstance(value, float) else 0
            fingerprints[field] = dict(correct=value, naive=naive[field], tol=tol, context=context)
    assert fingerprints
    return dict(answer=answer, naive=naive, fingerprints=fingerprints)


def nyl_r2s_ui(role):
    edits = subprocess.check_output([
        'pdftotext', '-layout', nyl_r2s_path('documents/methodology/dol_eta/eta_539_handbook_chapter.pdf'), '-'
    ], text=True)
    match = re.search(r'(c19)\s*=\s*\((c\d+)\s*\*\s*100\)\s*/\s*(c\d+)', edits)
    if not match:
        raise ValueError('The ETA edit specification does not identify the trigger rate.')
    rate_column, numerator, denominator = match.groups()
    if role == 'src':
        handbook = subprocess.check_output([
            'pdftotext', '-layout', nyl_r2s_path('documents/methodology/dol_eta/handbook_401_5th_2017.pdf'), '-'
        ], text=True)
        if not re.search(r'AT\. Average adjusted Total Continued Weeks Claimed', handbook):
            raise ValueError('The handbook does not define the requested trigger average.')
        start = end = '2020-03-28'
    elif role == 't1':
        start, end = '2021-04-01', '2021-06-30'
    elif role == 't2':
        start, end = '2020-04-01', '2020-06-30'
    else:
        raise ValueError(role)
    with duckdb.connect() as con:
        rows = con.execute(f'''
            SELECT report_week_ending, CAST({numerator} AS BIGINT), CAST(c8 AS BIGINT),
                   CAST({denominator} AS BIGINT), CAST({rate_column} AS DOUBLE)
            FROM read_parquet(?) WHERE report_week_ending BETWEEN ? AND ?
            ORDER BY report_week_ending
        ''', [nyl_r2s_path('datasets/ui_claims/tables/dol_eta_539/fact_ui_weekly_claims_ny.parquet'), start, end]).fetchall()
    assert rows and len({r[0] for r in rows}) == len(rows)

    def summarize(column):
        if role == 'src':
            row, = rows
            return dict(trigger_average=row[column], covered_jobs=row[3],
                        reconstructed_rate=math.floor(row[column] / row[3] * 10000) / 100,
                        filed_rate=row[4])
        if role == 't1':
            mean = sum(r[column] for r in rows) / len(rows)
            peak = min(rows, key=lambda r: (-r[column], r[0]))
            return dict(mean_trigger_caseload=round(mean, 4), peak_caseload=peak[column],
                        peak_report_week=peak[0], outreach_reserve=round(mean * 25, 2))
        threshold = 500000
        above = [r for r in rows if r[column] > threshold]
        return dict(first_escalation_week=above[0][0], escalation_weeks=len(above),
                    escalation_share_pct=round(len(above) / len(rows) * 100, 4),
                    closing_excess=rows[-1][column] - threshold)

    return nyl_r2s_result(summarize(1), summarize(2),
                         f'ETA 539 report weeks {start} through {end}; current continued claims substituted for the trigger average')


def nyl_r2s_jolts(role):
    if role == 'src':
        year, last_month, elements = '2021', '12', ('HI', 'QU')
    elif role == 't1':
        year, last_month, elements = '2023', '06', ('TS',)
    elif role == 't2':
        year, last_month, elements = '2024', '06', ('JO',)
    else:
        raise ValueError(role)
    with open(nyl_r2s_path('datasets/job_openings/raw/bls_jolts/jt.ratelevel'), newline='') as handle:
        levels = {row['ratelevel_code'].strip(): row['ratelevel_text'].strip()
                  for row in csv.DictReader(handle, delimiter='\t')}
    scale = {'Level - In Thousands': 1000}[levels['L']]
    with duckdb.connect() as con:
        rows = con.execute('''
            SELECT trim(series_id), report_month, CAST(value AS DOUBLE), src_file
            FROM read_parquet(?)
            WHERE year = ? AND report_month BETWEEN ? AND ?
              AND trim(series_id) LIKE 'JTS%L'
            ORDER BY series_id, report_month, src_file
        ''', [nyl_r2s_path('datasets/job_openings/tables/bls_jolts/fact_jolts_state_monthly_ny.parquet'),
              year, year + '-01', year + '-' + last_month]).fetchall()
    selected = [r for r in rows if r[0][-3:-1] in elements]
    unique = {}
    for series, month, value, origin in selected:
        key = (series, month)
        if key in unique and unique[key] != value:
            raise ValueError(f'Conflicting source copies at {key}: {origin}')
        unique[key] = value
    assert len(unique) < len(selected)
    records = [(series, month, value) for (series, month), value in unique.items()]

    def summarize(observations):
        if role == 'src':
            hires = sum(v for s, m, v in observations if s[-3:-1] == 'HI')
            quits = sum(v for s, m, v in observations if s[-3:-1] == 'QU')
            return dict(hires_thousands=hires, quits_thousands=quits,
                        hires_per_quit=round(hires / quits, 4), net_hiring_thousands=hires - quits)
        monthly = {}
        for series, month, value in observations:
            monthly[month] = monthly.get(month, 0) + value
        if role == 't1':
            total = sum(monthly.values())
            return dict(separations_thousands=total, monthly_separations_thousands=round(total / len(monthly), 4),
                        transition_reserve=total * scale * 10, months_covered=len(monthly))
        desks = {month: math.ceil(value * scale / 5000) for month, value in monthly.items()}
        peak = min(desks, key=lambda month: (-desks[month], month))
        return dict(total_desk_months=sum(desks.values()), peak_desks=desks[peak], peak_month=peak,
                    average_desks=round(sum(desks.values()) / len(desks), 4))

    return nyl_r2s_result(summarize(records), summarize([r[:3] for r in selected]),
                         f'{year} January through month {last_month}; source-file copies counted as additional observations')


def nyl_r2s_empire(role):
    indicator, year = {'src': ('NO', '2020'), 't1': ('PP', '2021'), 't2': ('PR', '2022')}[role]
    diffusion_path = 'datasets/regional_survey/raw/frb_ny_empire/esms_seasonallyadjusted_diffusion.csv'
    with open(nyl_r2s_path(diffusion_path), newline='') as handle:
        header = next(csv.reader(handle))
    diffusion, = [name for name in header if name.startswith(indicator + 'C')]
    with duckdb.connect() as con:
        rows = con.execute(f'''
            SELECT survey_date, CAST({diffusion} AS DOUBLE), CAST({indicator}CDSA AS DOUBLE),
                   CAST({indicator}CISA AS DOUBLE), CAST({indicator}CNSA AS DOUBLE)
            FROM read_parquet(?) WHERE survey_date LIKE ? ORDER BY survey_date
        ''', [nyl_r2s_path('datasets/regional_survey/tables/frb_ny_empire/fact_empire_state_survey_ny.parquet'), year + '%']).fetchall()
    assert len(rows) == 12
    if role == 'src':
        overview = Path(nyl_r2s_path('documents/methodology/frb_ny_empire/empire_survey_overview.html')).read_text()
        if 'increase' not in overview or 'decrease' not in overview:
            raise ValueError('Survey methodology lacks the response components.')
        if not all(abs(r[3] - r[2] - r[1]) <= 0.101 for r in rows):
            raise ValueError('The diffusion series no longer reconciles to its response components.')

    def summarize(column):
        if role == 'src':
            row = rows[-1]
            return dict(new_orders_balance=row[column], higher_orders_pct=row[3],
                        lower_orders_pct=row[2], unchanged_orders_pct=row[4])
        if role == 't1':
            peak = min(rows, key=lambda r: (-r[column], r[0]))
            return dict(high_pressure_months=sum(r[column] > 40 for r in rows),
                        annual_pressure_mean=round(sum(r[column] for r in rows) / len(rows), 4),
                        strongest_pressure_month=peak[0][:7], strongest_pressure_reading=peak[column])
        first = sum(r[column] for r in rows[:3]) / 3
        last = sum(r[column] for r in rows[-3:]) / 3
        return dict(opening_quarter_mean=round(first, 4), closing_quarter_mean=round(last, 4),
                    quarter_change_points=round(last - first, 4),
                    price_pressure_direction='rose' if last > first else 'fell' if last < first else 'unchanged')

    return nyl_r2s_result(summarize(1), summarize(2),
                         f'Empire {indicator} current conditions, {year}; decreasing-response share mistaken for the diffusion index')
