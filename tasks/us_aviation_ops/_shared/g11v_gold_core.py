"""Runtime weather coverage calculations for AV-REV-01."""
import datetime as dt
import json

import duckdb

from sources import src


def av_rev_01(role):
    scenario = 'us_aviation_ops'
    year = {'C': 2025, 'K': 2024}[role]
    manifest_rel = 'datasets/weather/tables/fact_weather_hourly/_materialization.json'
    with open(src(manifest_rel, scenario)) as handle:
        manifest = json.load(handle)
    partition = next(p for p in manifest['partitions'] if p['year'] == year)
    parquet_rel = partition['path'].removeprefix('output/')
    with duckdb.connect() as con:
        first, last, rows, observed_days, station_hours = con.execute('''
            SELECT min(CAST(observation_datetime_utc AS DATE)),
                   max(CAST(observation_datetime_utc AS DATE)), count(*),
                   count(DISTINCT CAST(observation_datetime_utc AS DATE)),
                   count(DISTINCT (station_id,
                         date_trunc('hour', CAST(observation_datetime_utc AS TIMESTAMP))))
            FROM read_parquet(?)
        ''', [src(parquet_rel, scenario)]).fetchone()
    if rows != partition['rows']:
        raise ValueError('Weather partition row count disagrees with its materialization record')
    calendar_start = dt.date(year, 1, 1)
    calendar_end = dt.date(year, 12, 31)
    calendar_days = (dt.date(year + 1, 1, 1) - calendar_start).days
    complete = first == calendar_start and last == calendar_end and observed_days == calendar_days
    status = 'Complete calendar year' if complete else 'Partial calendar year'
    if role == 'C':
        answer = {
            'coverage_start': first.isoformat(),
            'coverage_end': last.isoformat(),
            'represented_days': observed_days,
            'observation_count': rows,
            'station_hour_count': station_hours,
            'coverage_assessment': status,
        }
        naive = {
            'coverage_end': calendar_end.isoformat(),
            'represented_days': calendar_days,
            'coverage_assessment': 'Complete calendar year',
        }
        context = 'Apply the complete-calendar-year convention to the requested partition.'
    else:
        if not complete:
            raise ValueError('The old-period archive no longer supports a complete-year denominator')
        answer = {
            'coverage_start': first.isoformat(),
            'coverage_end': last.isoformat(),
            'represented_days': calendar_days,
            'observation_count': rows,
            'observations_per_day': round(rows / calendar_days, 6),
            'coverage_assessment': status,
        }
        naive = {
            'represented_days': observed_days,
            'observations_per_day': round(rows / observed_days, 6),
        }
        context = ('Apply the candidate new rule using this partition\'s observed coverage. '
                   'It agrees with the old rule here; selective-retention separation is absent.')
    fingerprints = {
        field: {'correct': answer[field], 'naive': value,
                'tol': 1e-6 if field == 'observations_per_day' else 0,
                'context': context}
        for field, value in naive.items()
    }
    return {
        'task_id': f'us_aviation_ops.g11v_av_rev_01_{role.lower()}',
        'answer': answer,
        'fingerprints': fingerprints,
    }


def av_rev_01_pilot2_rosters():
    import re
    import subprocess

    rosters = []
    for year in (2023, 2024):
        path = f'documents/regulation/dot_atcr_monthly/raw/atcr-{year}-03.pdf'
        text = subprocess.check_output(
            ['pdftotext', '-layout', src(path, 'us_aviation_ops'), '-'], text=True)
        appendix = next(page for page in text.split('\f')
                        if 'Technical Reporting Directive' in page)
        section = appendix.split('Data to DOT and to CRS Vendors*', 1)[1]
        required = section.split('Voluntary Reporting', 1)[0]
        carriers = sorted(set(re.findall(
            r' {10,}([A-Z0-9]{2}) +[A-Z][a-zA-Z]', required)))
        date_match = re.search(r'effective\s+(\w+\s+\d+,\s+\d{4})', appendix)
        effective = dt.datetime.strptime(
            ' '.join(date_match.group(1).split()), '%B %d, %Y').date()
        if not carriers or effective.year != year:
            raise ValueError('Could not reconcile the required reporting roster and effective date')
        rosters.append({'path': path, 'effective': effective, 'carriers': carriers})
    return sorted(rosters, key=lambda roster: roster['effective'])


def av_rev_01_pilot2_answers(role):
    year, airport = {
        'c': (2024, None), 'n1': (2024, 'ATL'),
        'n2': (2024, 'DTW'), 'k': (2023, None),
    }[role]
    rosters = av_rev_01_pilot2_rosters()
    path = f'datasets/flight_event/tables/bts_ontime/year={year}/{year}-01.csv'
    with duckdb.connect() as con:
        rows = con.execute('''
            SELECT Reporting_Airline, count(*) AS scheduled,
                   sum(CAST(Cancelled AS DOUBLE)) AS cancelled,
                   sum(coalesce(CAST(DepDelayMinutes AS DOUBLE), 0)) AS delay_minutes
            FROM read_csv(?, all_varchar=true)
            WHERE CAST(FlightDate AS DATE) >= make_date(?, 1, 1)
              AND CAST(FlightDate AS DATE) < make_date(?, 2, 1)
              AND (? IS NULL OR Origin = ?)
            GROUP BY Reporting_Airline
        ''', [src(path, 'us_aviation_ops'), year, year, airport, airport]).fetchall()
    answers = []
    for roster in rosters:
        selected = [row for row in rows if row[0] in roster['carriers']]
        scheduled = sum(row[1] for row in selected)
        cancelled = int(sum(row[2] for row in selected))
        if not scheduled:
            raise ValueError('The reporting cohort has no scheduled flights in this context')
        answers.append({
            'scheduled_flights': scheduled,
            'cancelled_flights': cancelled,
            'cancellation_pct': round(100 * cancelled / scheduled, 6),
            'departure_delay_minutes': int(sum(row[3] for row in selected)),
        })
    context = dt.date(year, 1, 1)
    current = max(i for i, roster in enumerate(rosters) if roster['effective'] <= context)
    return answers, current


def av_rev_01_pilot2_result(role):
    answers, current = av_rev_01_pilot2_answers(role)
    answer = answers[current]
    other = answers[1 - current]
    fingerprints = {
        field: {'correct': value, 'naive': other[field],
                'tol': 0.000001 if field == 'cancellation_pct' else 0.5}
        for field, value in answer.items() if value != other[field]
    }
    return {'task_id': f'us_aviation_ops.g11s_av_rev_01_{role}',
            'answer': answer, 'fingerprints': fingerprints}

