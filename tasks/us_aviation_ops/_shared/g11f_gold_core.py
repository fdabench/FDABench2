"""Runtime reference computations for the aviation understanding supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import io
import json
import re
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb


def av_r2s_pdf_text(path, member=None):
    data = Path(path).read_bytes()
    if member:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            data = archive.read(member)
    return subprocess.run(['pdftotext', '-layout', '-', '-'], input=data,
                          capture_output=True, check=True).stdout.decode()


def av_r2s_weather(c, output, role, naive):
    zones = {'src': ('KATL', 'America/New_York'),
             't1': ('KJFK', 'America/New_York'), 't2': ('KORD', 'America/Chicago')}
    airport, zone = zones[role]
    documentation = av_r2s_pdf_text(output / 'documents/methodology/aviation_data_methodology/raw/noaa_lcd_documentation.pdf')
    assert 'Times are in Local Standard Time (LST)' in documentation
    standard_offset = datetime(2024, 1, 1, tzinfo=ZoneInfo(zone)).utcoffset().total_seconds()
    seconds = 0 if naive else -int(standard_offset)
    clock = f"cast(observation_datetime_utc AS TIMESTAMP) + INTERVAL {seconds} SECOND"
    if role == 'src':
        raw = output / 'datasets/weather/raw/noaa_lcd_airport/year=2024/KATL_72219013874.csv'
        row = c.execute(f"""
            SELECT min({clock}), max({clock}), count(*)
            FROM fact_weather_hourly f
            WHERE airport_icao = ? AND observation_datetime_utc >= '2024-01-01'
              AND observation_datetime_utc < '2024-02-01'
              AND EXISTS (SELECT 1 FROM read_csv_auto(?, all_varchar=true) r
                          WHERE r.DATE = f.observation_datetime_utc
                            AND r.STATION = f.station_id AND r.REPORT_TYPE = f.report_type)
        """, [airport, str(raw)]).fetchone()
        first, last, count = row
        return {'archive_start_utc': first.isoformat() + 'Z',
                'archive_end_utc': last.isoformat() + 'Z',
                'elapsed_coverage_hours': round((last - first).total_seconds() / 3600, 4),
                'reconciled_observations': count}
    base = f"""SELECT {clock} utc_time,
               try_cast(hourly_dry_bulb_temperature_f AS DOUBLE) temperature
               FROM fact_weather_hourly WHERE airport_icao = ?"""
    if role == 't1':
        row = c.execute(f"""WITH readings AS ({base})
            SELECT count(*), avg(temperature), sum(greatest(temperature - 68, 0))
            FROM readings WHERE utc_time >= TIMESTAMP '2024-07-04 00:00:00'
              AND utc_time < TIMESTAMP '2024-07-04 06:00:00' AND temperature IS NOT NULL
        """, [airport]).fetchone()
        count, mean, excess = row
        return {'readings_in_window': count, 'mean_temperature_f': round(mean, 4),
                'warmth_degree_readings': round(excess, 4),
                'monitoring_charge_usd': round(excess * 2, 2)}
    row = c.execute(f"""WITH readings AS ({base})
        SELECT hour(utc_time), avg(temperature), count(*), count(DISTINCT cast(utc_time AS DATE))
        FROM readings WHERE utc_time >= TIMESTAMP '2024-01-01'
          AND utc_time < TIMESTAMP '2024-02-01' AND temperature IS NOT NULL
        GROUP BY 1 ORDER BY 2, 1 LIMIT 1
    """, [airport]).fetchone()
    hour, mean, count, days = row
    return {'coldest_utc_hour': hour, 'coldest_hour_mean_f': round(mean, 4),
            'coldest_hour_readings': count, 'coldest_hour_days': days}


def av_r2s_certification(c, output, role, naive):
    text = av_r2s_pdf_text(output / 'datasets/aircraft_dimension/raw/faa_aircraft_registry/snapshot-2026-04.zip', 'ardata.pdf')
    standard = re.search(r'(\d)\s*-\s*Standard', text).group(1)
    normal = re.search(r'([A-Z])\s*-\s*Normal', text).group(1)
    utility = re.search(r'([A-Z])\s*-\s*Utility', text).group(1)
    if role == 'src':
        eligible = "certification_class = ?" if naive else "starts_with(certification_class, ?) AND contains(certification_class, ?) AND contains(certification_class, ?)"
        parameters = [standard + normal + utility] if naive else [standard, normal, utility]
        row = c.execute(f"""SELECT count(*), count(DISTINCT mfr_mdl_code), median(year_mfr),
                  100.0 * count(*) / (SELECT count(*) FROM dim_aircraft_registry
                  WHERE registrant_state='AK' AND starts_with(certification_class, ?))
                  FROM dim_aircraft_registry WHERE registrant_state='AK' AND {eligible}
        """, [standard] + parameters).fetchone()
        count, models, median_year, percent = row
        return {'dual_operation_aircraft': count, 'dual_operation_models': models,
                'median_build_year': float(median_year), 'share_of_standard_pct': round(percent, 4)}
    operation = normal if role == 't1' else utility
    eligible = "r.certification_class = ?" if naive else "starts_with(r.certification_class, ?) AND contains(r.certification_class, ?)"
    parameters = [standard + operation] if naive else [standard, operation]
    if role == 't1':
        count, models = c.execute(f"""SELECT count(*), count(DISTINCT mfr_mdl_code)
            FROM dim_aircraft_registry r WHERE registrant_state='TX' AND {eligible}
        """, parameters).fetchone()
        return {'outreach_aircraft': count, 'outreach_models': models,
                'mailing_budget_usd': count * 25, 'briefing_sessions': (count + 39) // 40}
    count, seats, mean, builders = c.execute(f"""
        SELECT count(*), sum(m.seat_count), avg(m.seat_count), count(DISTINCT m.manufacturer_name)
        FROM dim_aircraft_registry r JOIN dim_aircraft_model m USING (mfr_mdl_code)
        WHERE registrant_state='FL' AND {eligible} AND m.seat_count IS NOT NULL
    """, parameters).fetchone()
    return {'fleet_aircraft': count, 'reference_seats': seats,
            'mean_reference_seats': round(mean, 4), 'manufacturers_represented': builders}


def av_r2s_departures(c, output, role, naive):
    year, month, carrier = {'src': (2023, 9, 'DL'), 't1': (2024, 7, 'AA'),
                            't2': (2025, 2, 'UA')}[role]
    csv = output / f'datasets/flight_event/tables/bts_ontime/year={year}/{year}-{month:02d}.csv'
    c.execute('CREATE TEMP VIEW departures AS SELECT * FROM read_csv_auto('
              + "'" + str(csv).replace("'", "''") + "', all_varchar=true)")
    if role == 'src':
        from bs4 import BeautifulSoup
        doc = output / 'documents/methodology/aviation_data_methodology/raw/bts_ontime_table_info.html'
        description = BeautifulSoup(doc.read_text(), 'html.parser').get_text(' ', strip=True)
        assert 'report the last gate departure time before wheels-off time' in description
        first, last, takeoff = c.execute("""SELECT FirstDepTime, DepTime, WheelsOff
            FROM departures WHERE Reporting_Airline=? AND FlightDate='2023-09-09'
            AND Flight_Number_Reporting_Airline='463' AND Origin='JFK' AND Dest='SEA'
        """, [carrier]).fetchone()
        if naive:
            first = last
        minutes = lambda s: (int(s) // 100 * 60 + int(s) % 100) % (24 * 60)
        display = lambda s: f'{minutes(s) // 60:02d}:{minutes(s) % 60:02d}'
        return {'initial_pushback_local': display(first), 'final_pushback_local': display(last),
                'takeoff_local': display(takeoff),
                'pushback_interval_minutes': (minutes(last) - minutes(first)) % (24 * 60)}
    clock = 'DepTime' if naive else 'coalesce(nullif(trim(FirstDepTime),\'\'), DepTime)'
    base = f"""SELECT *, (try_cast({clock} AS INTEGER) // 100) % 24 AS pushback_hour
               FROM departures WHERE Reporting_Airline=? AND try_cast(Cancelled AS DOUBLE)=0"""
    if role == 't1':
        count, days, tails = c.execute(f"""WITH flights AS ({base})
            SELECT count(*), count(DISTINCT FlightDate), count(DISTINCT nullif(trim(Tail_Number),''))
            FROM flights WHERE Origin='DFW' AND pushback_hour >= 6 AND pushback_hour < 9
        """, [carrier]).fetchone()
        return {'morning_pushbacks': count, 'service_days': days,
                'aircraft_served': tails, 'dispatch_budget_usd': count * 12}
    hour, count, days, percent = c.execute(f"""WITH flights AS ({base}), hourly AS (
        SELECT pushback_hour, count(*) n, count(DISTINCT FlightDate) AS operating_dates
        FROM flights WHERE pushback_hour IS NOT NULL GROUP BY 1)
        SELECT pushback_hour, n, operating_dates, 100.0*n/sum(n) OVER ()
        FROM hourly ORDER BY n DESC, pushback_hour LIMIT 1
    """, [carrier]).fetchone()
    return {'peak_local_hour': hour, 'peak_hour_departures': count,
            'peak_hour_days': days, 'peak_hour_share_pct': round(percent, 4)}


def av_r2s_run(private_file, event_number, role, tolerances):
    output = Path(_DATA_ROOT) / 'us_aviation_ops/output'
    routine = {1: av_r2s_weather, 2: av_r2s_certification, 3: av_r2s_departures}[event_number]
    with duckdb.connect(str(output / 'duckdb/us_aviation_ops.duckdb'), read_only=True) as c:
        c.execute('SET threads=2')
        c.execute('SET enable_progress_bar=false')
        answer = routine(c, output, role, False)
        if event_number == 3:
            c.execute('DROP VIEW departures')
        naive = routine(c, output, role, True)
    task = json.loads((Path(private_file).resolve().parents[1] / 'task.json').read_text())
    fingerprints = {field: {'correct': value, 'naive': naive[field], 'tol': tolerances[field],
                           'context': task['deliverable']['answer_spec']['fields'][field]['desc']}
                    for field, value in answer.items()}
    print(json.dumps({'task_id': task['task_id'], 'answer': answer, 'fingerprints': fingerprints},
                     sort_keys=True, separators=(',', ':')))
