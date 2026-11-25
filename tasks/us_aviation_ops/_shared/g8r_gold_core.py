"""Runtime gold core for AV-JIT-02 airport-month weather/delay briefs."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"


def compute(airport_iata: str, period: str):
    """Compute the unified airport-month contract from the read-only database."""
    year, month = (int(x) for x in period.split("-"))
    con = duckdb.connect(DB, read_only=True)
    try:
        icao_row = con.execute(
            "SELECT airport_icao FROM xw_airport_codes WHERE airport_iata = ? LIMIT 1",
            [airport_iata],
        ).fetchone()
        if not icao_row:
            raise ValueError(f"unknown airport_iata: {airport_iata}")
        icao = icao_row[0]
        flight_sql = """
            SELECT count(*) AS flight_rows,
                   count(*) FILTER (WHERE Cancelled <> '1.00'
                     AND try_cast(ArrDelayMinutes AS DOUBLE) IS NOT NULL) AS eligible_arrivals,
                   count(*) FILTER (WHERE Cancelled <> '1.00'
                     AND try_cast(ArrDelayMinutes AS DOUBLE) < 15) AS on_time_arrivals,
                   count(*) FILTER (WHERE Cancelled <> '1.00'
                     AND try_cast(ArrDelayMinutes AS DOUBLE) = 15) AS exactly_15_count
            FROM flight_event_bts_ontime
            WHERE Origin = ? AND Year = ? AND try_cast(Month AS INTEGER) = ?
        """
        flight_rows, eligible, on_time, exactly_15 = con.execute(
            flight_sql, [airport_iata, year, month]
        ).fetchone()
        weather_sql = """
            SELECT count(*) AS observation_rows,
                   count(DISTINCT date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP))) AS unique_hours,
                   count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'
                     OR try_cast(hourly_precipitation_inches AS DOUBLE) > 0) AS precipitation_events,
                   count(*) FILTER (WHERE try_cast(hourly_precipitation_inches AS DOUBLE) > 0) AS positive_numeric_rows
            FROM fact_weather_hourly
            WHERE airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?
        """
        obs_rows, unique_hours, precip_events, positive_numeric = con.execute(
            weather_sql, [icao, year, period]
        ).fetchone()
        type_rows = con.execute(
            """
            SELECT rtrim(report_type) AS report_type, count(*) AS observation_rows
            FROM fact_weather_hourly
            WHERE airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?
            GROUP BY 1
            ORDER BY observation_rows DESC, report_type
            LIMIT 3
            """,
            [icao, year, period],
        ).fetchall()
        answer = {
            "airport_iata": airport_iata,
            "airport_icao": icao,
            "period": period,
            "flight_rows": flight_rows,
            "eligible_arrivals": eligible,
            "strict_on_time_rate": round(on_time / eligible, 6) if eligible else None,
            "exactly_15_count": exactly_15,
            "weather_observation_rows": obs_rows,
            "weather_unique_hours": unique_hours,
            "precipitation_event_rate": round(precip_events / obs_rows, 6) if obs_rows else None,
            "top_weather_report_types": [
                {
                    "report_type": typ,
                    "observation_rows": n,
                    "share": round(n / obs_rows, 6) if obs_rows else None,
                }
                for typ, n in type_rows
            ],
        }
        fingerprints = {
            "flight_rows": {"correct": flight_rows, "naive": eligible, "tol": 0, "context": "airport-month flights"},
            "strict_on_time_rate": {
                "correct": on_time / eligible if eligible else None,
                "naive": on_time / flight_rows if flight_rows else None,
                "tol": 1e-12,
                "context": "eligible-arrival denominator",
            },
            "weather_unique_hours": {"correct": unique_hours, "naive": obs_rows, "tol": 0, "context": "UTC station-hours"},
            "precipitation_event_rate": {
                "correct": precip_events / obs_rows if obs_rows else None,
                "naive": positive_numeric / obs_rows if obs_rows else None,
                "tol": 1e-12,
                "context": "trace T counts as an event",
            },
            "report_type_order": {
                "correct": [typ for typ, _ in type_rows],
                "naive": [typ for typ, _ in reversed(type_rows)],
                "tol": 0,
                "context": "descending observation rows then report_type",
            },
        }
        checks = {
            "airport_iata": airport_iata,
            "airport_icao": icao,
            "period": period,
            "flight_rows": flight_rows,
            "weather_observation_rows": obs_rows,
            "weather_unique_hours": unique_hours,
        }
        return answer, fingerprints, checks
    finally:
        con.close()
