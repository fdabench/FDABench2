"""Runtime aggregates and counterfactuals for the batch aviation targets."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import json

import duckdb


def registry_exposure(c, p, naive=False):
    registry_key = "trim(r.n_number)" if naive else "'N' || trim(r.n_number)"
    row = c.execute(f"""
        SELECT count(*), count(DISTINCT trim(f.Tail_Number)),
               coalesce(sum(try_cast(f.Distance AS BIGINT)), 0)
        FROM flight_event_bts_ontime f
        JOIN dim_aircraft_registry r ON trim(f.Tail_Number) = {registry_key}
        WHERE f.Year = ? AND try_cast(f.Month AS INTEGER) = ?
          AND f.Reporting_Airline = ? AND try_cast(f.Cancelled AS DOUBLE) = 0
          AND r.year_mfr < ?
    """, [p['year'], p['month'], p['carrier'], p['built_before']]).fetchone()
    flights, aircraft, miles = map(int, row)
    return dict(eligible_departures=flights, aircraft_in_scope=aircraft,
                distance_exposure_miles=miles,
                maintenance_reserve_usd=round(miles * p['dollars_per_mile'], 2))


def severe_delay(c, p, naive=False):
    delay = ("try_cast(ArrDelay AS DOUBLE)" if naive else
             "CASE WHEN try_cast(Diverted AS DOUBLE) = 1 "
             "THEN try_cast(DivArrDelay AS DOUBLE) ELSE try_cast(ArrDelay AS DOUBLE) END")
    row = c.execute(f"""
        WITH flights AS (
            SELECT FlightDate, Dest, {delay} AS delay
            FROM flight_event_bts_ontime
            WHERE Year = ? AND try_cast(Month AS INTEGER) = ?
              AND Reporting_Airline = ?
        )
        SELECT count(*), coalesce(sum(delay - ?), 0),
               count(DISTINCT FlightDate), count(DISTINCT Dest)
        FROM flights WHERE delay > ?
    """, [p['year'], p['month'], p['carrier'], p['allowance'], p['allowance']]).fetchone()
    count, excess, days, destinations = row
    return dict(escalation_cases=int(count), excess_delay_minutes=round(float(excess), 2),
                service_days_affected=int(days), destination_teams_affected=int(destinations))


def visibility_workload(c, p, naive=False):
    visibility = ("try_cast(hourly_visibility_miles AS DOUBLE)" if naive else
                  "try_cast(regexp_extract(trim(hourly_visibility_miles), "
                  "'^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE)")
    row = c.execute(f"""
        WITH observations AS (
            SELECT substr(observation_datetime_utc, 1, 10) AS day,
                   {visibility} AS visibility
            FROM fact_weather_hourly
            WHERE airport_icao = ? AND year = ?
              AND substr(observation_datetime_utc, 1, 7) = ?
        )
        SELECT count(*), count(DISTINCT day), coalesce(avg(visibility), 0)
        FROM observations WHERE visibility < ?
    """, [p['airport'], p['year'], p['period'], p['limit_miles']]).fetchone()
    count, days, mean = row
    return dict(alert_observations=int(count), alert_calendar_days=int(days),
                mean_alert_visibility_miles=round(float(mean), 4),
                review_budget_usd=round(count * p['dollars_per_alert'], 2))


def landing_overrun(c, p, naive=False):
    delay = ("try_cast(ArrDelay AS DOUBLE)" if naive else
             "try_cast(ArrDelay AS DOUBLE) - try_cast(TaxiIn AS DOUBLE)")
    row = c.execute(f"""
        WITH arrivals AS (
            SELECT Reporting_Airline, FlightDate, {delay} AS delay
            FROM flight_event_bts_ontime
            WHERE Year = ? AND try_cast(Month AS INTEGER) = ? AND Dest = ?
              AND try_cast(Cancelled AS DOUBLE) = 0
              AND try_cast(Diverted AS DOUBLE) = 0
              AND try_cast(ArrDelay AS DOUBLE) IS NOT NULL
              AND try_cast(TaxiIn AS DOUBLE) IS NOT NULL
              AND nullif(trim(WheelsOn), '') IS NOT NULL
              AND nullif(trim(CRSArrTime), '') IS NOT NULL
        )
        SELECT count(*), coalesce(sum(delay), 0),
               count(DISTINCT Reporting_Airline), count(DISTINCT FlightDate)
        FROM arrivals WHERE delay > 0
    """, [p['year'], p['month'], p['airport']]).fetchone()
    count, minutes, carriers, days = row
    return dict(late_landings=int(count), airborne_overrun_minutes=round(float(minutes), 2),
                carriers_affected=int(carriers), operating_days_affected=int(days))


def endpoint_budget(c, p, naive=False):
    metric = {'passengers': 'passengers', 'departures': 'departures_performed'}[p['metric']]
    present = "WHERE code IS NOT NULL AND trim(code) <> ''" if naive else ""
    row = c.execute(f"""
        WITH selected AS (
            SELECT origin, dest FROM fact_t100_segment WHERE year = ? AND {metric} >= ?
        ), endpoints AS (
            SELECT origin AS code FROM selected UNION ALL SELECT dest AS code FROM selected
        ), matches AS (
            SELECT e.code, x.airport_iata IS NOT NULL AS matched
            FROM endpoints e LEFT JOIN xw_airport_codes x ON e.code = x.airport_iata
            {present}
        )
        SELECT count(*), count(*) FILTER (WHERE NOT matched),
               count(*) FILTER (WHERE matched) FROM matches
    """, [p['year'], p['minimum']]).fetchone()
    total, unresolved, matched = map(int, row)
    hours = unresolved * p['minutes_per_endpoint'] / 60
    return dict(remediation_endpoints=unresolved, analyst_hours=round(hours, 2),
                remediation_budget_usd=round(hours * p['hourly_rate'], 2),
                reference_coverage_pct=round(100 * matched / total, 4) if total else 0.0)


def run_gold(private_path, config):
    private_path = Path(private_path).resolve()
    task = json.loads((private_path.parents[1] / 'task.json').read_text())
    db = Path(_DATA_ROOT) / 'us_aviation_ops/output/duckdb/us_aviation_ops.duckdb'
    calculators = {'registry': registry_exposure, 'diversion': severe_delay,
                   'visibility': visibility_workload, 'landing': landing_overrun,
                   'endpoints': endpoint_budget}
    with duckdb.connect(str(db), read_only=True) as c:
        c.execute('SET threads = 2')
        if config['routine'] in {'registry', 'diversion', 'landing'}:
            p = config['parameters']
            csv = (Path(_DATA_ROOT) / 'us_aviation_ops/output/datasets/flight_event/tables'
                   / 'bts_ontime' / f"year={p['year']}" / f"{p['year']}-{p['month']:02d}.csv")
            csv_sql = str(csv).replace("'", "''")
            c.execute(f"""CREATE TEMP VIEW flight_event_bts_ontime AS
                SELECT * FROM read_csv_auto('{csv_sql}', all_varchar=true,
                                            union_by_name=true, hive_partitioning=true)""")
        calculate = calculators[config['routine']]
        answer = calculate(c, config['parameters'])
        naive = calculate(c, config['parameters'], naive=True)
    fingerprints = {
        field: {'correct': value, 'naive': naive[field],
                'tol': config['tolerances'][field], 'context': config['contexts'][field]}
        for field, value in answer.items()
    }
    print(json.dumps({'task_id': task['task_id'], 'answer': answer,
                      'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
