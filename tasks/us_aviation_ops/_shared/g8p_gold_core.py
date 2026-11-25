"""Runtime gold calculations shared by the twelve A3 pilot slots."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import re
from datetime import datetime

import duckdb

DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"


def parse_task(title: str, contract: str):
    """Extract the slot parameters from the task's human-readable title."""
    names = {
        "American Airlines": "AA",
        "Delta": "DL",
        "United Airlines": "UA",
        "Southwest Airlines": "WN",
    }
    entity = next((code for name, code in names.items() if name in title), None)
    if contract.startswith("r1_04") or contract.startswith("r1_05"):
        m = re.search(r"\bK[A-Z]{3}\b", title)
        entity = m.group(0) if m else entity
    m = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\b", title)
    if not m:
        raise ValueError(f"cannot extract period from {title!r}")
    period = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%B %Y").strftime("%Y-%m")
    return entity, period


def _flight_where(entity, period):
    year, month = period.split("-")
    return "Reporting_Airline = ? AND Year = ? AND try_cast(Month AS INTEGER) = ?", [entity, int(year), int(month)]


def compute(entity, period, contract):
    """Compute one answer contract directly from the read-only scenario database."""
    con = duckdb.connect(DB, read_only=True)
    try:
        if contract.startswith("r1_01"):
            where, args = _flight_where(entity, period)
            row = con.execute(
                f"""SELECT
                    avg(try_cast(DepDelay AS DOUBLE)),
                    avg(try_cast(DepDelayMinutes AS DOUBLE)),
                    median(try_cast(DepDelay AS DOUBLE)),
                    count(try_cast(DepDelay AS DOUBLE)),
                    count(try_cast(DepDelayMinutes AS DOUBLE)),
                    count(*)
                FROM flight_event_bts_ontime WHERE {where}""", args).fetchone()
            signed_mean, clamped_mean, signed_median, signed_count, clamped_count, total_rows = row
            answer = ({
                "signed_mean": round(signed_mean, 6),
                "clamped_mean": round(clamped_mean, 6),
                "signed_count": signed_count,
                "clamped_count": clamped_count,
            } if contract.endswith("near") else {
                "signed_median": round(signed_median, 6),
                "clamped_mean": round(clamped_mean, 6),
                "signed_count": signed_count,
                "clamped_count": clamped_count,
            })
            fingerprints = ({
                "signed_mean": {"correct": signed_mean, "naive": clamped_mean, "tol": 1e-9, "context": "minutes"},
                "signed_count": {"correct": signed_count, "naive": total_rows, "tol": 0, "context": "rows"},
            } if contract.endswith("near") else {
                "signed_median": {"correct": signed_median, "naive": clamped_mean, "tol": 1e-9, "context": "minutes"},
                "signed_count": {"correct": signed_count, "naive": total_rows, "tol": 0, "context": "rows"},
            })
        elif contract.startswith("r1_02"):
            where, args = _flight_where(entity, period)
            base = f"FROM flight_event_bts_ontime WHERE {where} AND Diverted = '1.00'"
            diverted, usable, mean_delay = con.execute(
                f"SELECT count(*), count(try_cast(DivArrDelay AS DOUBLE)), avg(try_cast(DivArrDelay AS DOUBLE)) {base}", args).fetchone()
            if contract.endswith("near"):
                answer = {"diverted_count": diverted, "usable_count": usable, "coverage": round(usable / diverted, 6), "mean_final_arrival_delay": round(mean_delay, 6)}
                fingerprints = {
                    "usable_count": {"correct": usable, "naive": diverted, "tol": 0, "context": "flights"},
                    "mean_final_arrival_delay": {"correct": mean_delay, "naive": 0.0, "tol": 1e-9, "context": "minutes"},
                }
            else:
                rows = con.execute(f"""SELECT DivReachedDest, count(*), count(try_cast(DivArrDelay AS DOUBLE)), avg(try_cast(DivArrDelay AS DOUBLE))
                    {base} GROUP BY DivReachedDest ORDER BY DivReachedDest""", args).fetchall()
                audit = [{"reached_destination": reached, "diverted_count": n, "usable_final_delay": u, "coverage": round(u / n, 6), "mean_delay": round(avg, 6) if avg is not None else None} for reached, n, u, avg in rows]
                answer = {"audit": audit}
                fingerprints = {
                    "destination_rows": {"correct": diverted, "naive": 0, "tol": 0, "context": "flights"},
                    "usable_delay_rows": {"correct": usable, "naive": diverted, "tol": 0, "context": "observations"},
                }
        elif contract.startswith("r1_03"):
            where, args = _flight_where(entity, period)
            base = f"FROM flight_event_bts_ontime WHERE {where}"
            records, cancelled, dep_miss, arr_miss, exclusion, zero_fill = con.execute(
                f"""SELECT count(*), count(*) FILTER (WHERE Cancelled='1.00'),
                    count(*) FILTER (WHERE Cancelled='1.00' AND try_cast(DepDelay AS DOUBLE) IS NULL),
                    count(*) FILTER (WHERE Cancelled='1.00' AND try_cast(ArrDelay AS DOUBLE) IS NULL),
                    avg(try_cast(DepDelay AS DOUBLE)) FILTER (WHERE Cancelled <> '1.00'),
                    avg(coalesce(try_cast(DepDelay AS DOUBLE), 0.0))
                    {base}""", args).fetchone()
            if contract.endswith("near"):
                answer = {"records": records, "cancelled": cancelled, "departure_missing_share": round(dep_miss / cancelled, 6), "arrival_missing_share": round(arr_miss / cancelled, 6), "exclusion_mean": round(exclusion, 6), "zero_fill_mean": round(zero_fill, 6)}
                fingerprints = {
                    "cancelled_missing_departure": {"correct": dep_miss, "naive": 0, "tol": 0, "context": "rows"},
                    "exclusion_vs_zero_fill": {"correct": exclusion, "naive": zero_fill, "tol": 1e-9, "context": "minutes"},
                }
            else:
                rows = con.execute(f"""SELECT coalesce(CancellationCode, 'NONE') reason, count(*) records,
                    count(*) FILTER (WHERE Cancelled='1.00') cancelled,
                    count(try_cast(DepDelay AS DOUBLE)) FILTER (WHERE Cancelled <> '1.00') observed,
                    avg(try_cast(DepDelay AS DOUBLE)) FILTER (WHERE Cancelled <> '1.00') mean
                    {base} GROUP BY 1 ORDER BY CASE WHEN reason='NONE' THEN 1 ELSE 0 END, reason""", args).fetchall()
                answer = {"reason_audit": [{"reason": reason, "records": n, "cancelled": c, "observed_departures": obs, "noncancelled_mean": round(avg, 6) if avg is not None else None} for reason, n, c, obs, avg in rows]}
                fingerprints = {
                    "reason_rows": {"correct": records, "naive": 0, "tol": 0, "context": "rows"},
                    "cancelled_reason_rows": {"correct": cancelled, "naive": 0, "tol": 0, "context": "rows"},
                }
        elif contract.startswith("r1_04"):
            year, month = period.split("-")
            base = "airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?"
            args = [entity, int(year), period]
            raw = con.execute(f"SELECT count(*) FROM fact_weather_hourly WHERE {base}", args).fetchone()[0]
            distinct = con.execute(f"SELECT count(DISTINCT date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP))) FROM fact_weather_hourly WHERE {base}", args).fetchone()[0]
            if contract.endswith("near"):
                answer = {"observation_rows": raw, "distinct_station_hours": distinct, "duplicate_rows": raw - distinct, "inflation_factor": round(raw / distinct, 6)}
                fingerprints = {"duplicate_rows": {"correct": raw - distinct, "naive": 0, "tol": 0, "context": "rows"}, "distinct_hours": {"correct": distinct, "naive": raw, "tol": 0, "context": "station-hours"}}
            else:
                rows = con.execute(f"""SELECT rtrim(report_type) report_type, count(*) observations,
                    count(DISTINCT date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP))) unique_hours
                    FROM fact_weather_hourly WHERE {base} GROUP BY report_type ORDER BY report_type""", args).fetchall()
                unique_by_type = sum(u for _, _, u in rows)
                answer = {"report_types": [{"report_type": typ, "observation_rows": n, "unique_station_hours": u, "duplicate_rows": n-u} for typ,n,u in rows]}
                fingerprints = {"raw_rows": {"correct": raw, "naive": unique_by_type, "tol": 0, "context": "rows"}, "duplicate_rows": {"correct": raw-unique_by_type, "naive": 0, "tol": 0, "context": "rows"}}
        elif contract.startswith("r1_05"):
            year, month = period.split("-")
            base = "airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?"
            args = [entity, int(year), period]
            total, usable, parsed = con.execute(f"""SELECT count(*), count(*) FILTER (WHERE hourly_visibility_miles IS NOT NULL),
                count(try_cast(regexp_extract(hourly_visibility_miles, '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE)) FROM fact_weather_hourly WHERE {base}""", args).fetchone()
            mean = con.execute(f"""SELECT avg(try_cast(regexp_extract(hourly_visibility_miles, '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE)) FROM fact_weather_hourly WHERE {base}""", args).fetchone()[0]
            qualified = con.execute(f"SELECT count(*) FROM fact_weather_hourly WHERE {base} AND regexp_matches(hourly_visibility_miles, 'V|\\*')", args).fetchone()[0]
            if contract.endswith("near"):
                answer = {"total_rows": total, "usable_rows": usable, "numeric_prefix_mean": round(mean, 6), "qualified_rows": qualified, "direct_cast_rows": con.execute(f"SELECT count(*) FROM fact_weather_hourly WHERE {base} AND regexp_matches(hourly_visibility_miles, 'V|\\*') AND try_cast(hourly_visibility_miles AS DOUBLE) IS NOT NULL", args).fetchone()[0]}
                fingerprints = {"qualified_rows": {"correct": qualified, "naive": 1 if qualified == 0 else 0, "tol": 0, "context": "observations"}, "numeric_prefix_mean": {"correct": mean, "naive": 0.0, "tol": 1e-9, "context": "miles"}}
            else:
                rows = con.execute(f"""SELECT CASE WHEN regexp_matches(hourly_visibility_miles, 'V') THEN 'V' WHEN regexp_matches(hourly_visibility_miles, '\\*') THEN '*' ELSE 'plain' END qualifier,
                    count(*), count(*), avg(try_cast(regexp_extract(hourly_visibility_miles, '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE))
                    FROM fact_weather_hourly WHERE {base} GROUP BY 1 ORDER BY CASE qualifier WHEN 'V' THEN 0 WHEN '*' THEN 1 ELSE 2 END""", args).fetchall()
                answer = {"qualifier_audit": [{"qualifier": q, "rows": n, "numeric_rows": p, "numeric_prefix_mean": round(a, 6) if a is not None else None} for q,n,p,a in rows]}
                fingerprints = {"qualified_rows": {"correct": qualified, "naive": 0, "tol": 0, "context": "observations"}, "parsed_rows": {"correct": total, "naive": 0, "tol": 0, "context": "observations"}}
        elif contract.startswith("r1_06"):
            where, args = _flight_where(entity, period)
            base = f"FROM flight_event_bts_ontime WHERE {where} AND Cancelled <> '1.00' AND try_cast(ArrDelayMinutes AS DOUBLE) IS NOT NULL"
            eligible, ontime, exact = con.execute(f"SELECT count(*), count(*) FILTER (WHERE try_cast(ArrDelayMinutes AS DOUBLE) < 15), count(*) FILTER (WHERE try_cast(ArrDelayMinutes AS DOUBLE) = 15) {base}", args).fetchone()
            rate = ontime / eligible
            if contract.endswith("near"):
                day, day_count = con.execute(f"SELECT FlightDate, count(*) {base} AND try_cast(ArrDelayMinutes AS DOUBLE) = 15 GROUP BY FlightDate ORDER BY count(*) DESC, FlightDate LIMIT 1", args).fetchone()
                answer = {"eligible_arrivals": eligible, "strict_on_time_rate": round(rate, 6), "peak_cutoff_day": day, "peak_cutoff_count": day_count, "arrival_event_basis": "gate_arrival"}
                fingerprints = {"strict_rate": {"correct": rate, "naive": 1-rate, "tol": 1e-9, "context": "fraction"}, "cutoff_count": {"correct": day_count, "naive": 0, "tol": 0, "context": "arrivals"}}
            else:
                rows = con.execute(f"SELECT Origin, count(*) n, count(*) FILTER (WHERE try_cast(ArrDelayMinutes AS DOUBLE) < 15) good, count(*) FILTER (WHERE try_cast(ArrDelayMinutes AS DOUBLE) = 15) exact {base} GROUP BY Origin ORDER BY n DESC, Origin LIMIT 5", args).fetchall()
                answer = {"airports": [{"origin": o, "eligible_arrivals": n, "strict_on_time_rate": round(g/n, 6), "exactly_15_count": x} for o,n,g,x in rows], "arrival_event_basis": "gate_arrival"}
                fingerprints = {"airport_rows": {"correct": len(rows), "naive": 0, "tol": 0, "context": "airports"}, "exactly_15_total": {"correct": sum(x for _,_,_,x in rows), "naive": 0, "tol": 0, "context": "arrivals"}}
        else:
            raise ValueError(contract)
        return answer, fingerprints
    finally:
        con.close()
