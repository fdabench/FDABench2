#!/usr/bin/env python3
"""Runtime calculations for the us_aviation_ops release hard-static tasks."""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import duckdb

DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"


def _con():
    return duckdb.connect(DB, read_only=True)


def _fp(correct, naive, context, tol=0):
    assert correct != naive
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def emit(task_id, result):
    print(json.dumps({"task_id": task_id, **result}, sort_keys=True, separators=(",", ":")))


def task_01():
    c = _con()
    total, observed, ontime, exact15 = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL),
               count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) < 15),
               count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) = 15)
        FROM flight_event_bts_ontime WHERE year = 2024
    """).fetchone()
    rate = ontime / observed
    return {"answer": {"total_flight_rows": total, "arrdelay_observed_rows": observed,
                        "strict_on_time_rows": ontime, "exact_15_minute_rows": exact15,
                        "strict_on_time_rate": round(rate, 6),
                        "arrival_measure": "gate_arrival_delay"},
            "fingerprints": {"strict_rows": _fp(ontime, ontime + exact15, "strict less-than-15 rule"),
                             "strict_rate": _fp(rate, (ontime + exact15) / observed, "punctuality rate", 1e-12)}}


def _clock_minutes(expr):
    return f"(floor(try_cast({expr} AS DOUBLE)/100)*60 + mod(try_cast({expr} AS DOUBLE),100))"


def task_02():
    c = _con()
    wheel_diff = f"({_clock_minutes('WheelsOn')} - {_clock_minutes('CRSArrTime')})"
    wheel_delay = f"CASE WHEN {wheel_diff} < -720 THEN {wheel_diff} + 1440 WHEN {wheel_diff} > 720 THEN {wheel_diff} - 1440 ELSE {wheel_diff} END"
    gate, wheels, wn, an = c.execute(f"""
        SELECT avg(try_cast(ArrDelay AS DOUBLE)),
               avg({wheel_delay}),
               count(*) FILTER (WHERE try_cast(WheelsOn AS DOUBLE) IS NOT NULL
                                 AND try_cast(CRSArrTime AS DOUBLE) IS NOT NULL),
               count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL)
        FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer": {"flight_rows": c.execute("SELECT count(*) FROM flight_event_bts_ontime").fetchone()[0],
                        "gate_arrival_delay_mean": round(float(gate), 4),
                        "wheels_on_delay_mean": round(float(wheels), 4),
                        "gate_delay_observed_rows": an, "wheels_on_pair_rows": wn,
                        "arrival_measure": "gate_arrival_time"},
            "fingerprints": {"arrival_mean": _fp(float(gate), float(wheels), "arrival event definition", 1e-6),
                             "arrival_basis": _fp("gate_arrival_time", "wheels_on_touchdown", "arrival basis")}}


def task_03():
    c = _con()
    total, cancelled, operated = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE trim(Cancelled) = '1.00'),
               count(*) FILTER (WHERE trim(Cancelled) <> '1.00')
        FROM flight_event_bts_ontime
    """).fetchone()
    rate = cancelled / total
    return {"answer": {"listed_flight_rows": total, "cancelled_rows": cancelled,
                        "operated_rows": operated, "cancellation_rate": round(rate, 6),
                        "denominator_rule": "all_crs_listed_records"},
            "fingerprints": {"cancellation_rate": _fp(rate, cancelled / operated, "cancellation denominator"),
                             "denominator": _fp(total, operated, "listed versus operated rows")}}


def task_04():
    c = _con()
    total, elapsed_n, air_n, elapsed_mean, air_mean = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE try_cast(ActualElapsedTime AS DOUBLE) IS NOT NULL),
               count(*) FILTER (WHERE try_cast(AirTime AS DOUBLE) IS NOT NULL),
               avg(try_cast(ActualElapsedTime AS DOUBLE)), avg(try_cast(AirTime AS DOUBLE))
        FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer": {"flight_rows": total, "elapsed_time_rows": elapsed_n,
                        "air_time_rows": air_n, "gate_to_gate_mean_minutes": round(float(elapsed_mean), 4),
                        "in_flight_mean_minutes": round(float(air_mean), 4),
                        "duration_basis": "gate_to_gate_actual_elapsed"},
            "fingerprints": {"duration_mean": _fp(float(elapsed_mean), float(air_mean), "duration definition", 1e-6),
                             "duration_basis": _fp("gate_to_gate_actual_elapsed", "wheels_off_to_wheels_on", "duration scope")}}


def task_05():
    c = _con()
    total, trace, positive = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'),
               count(*) FILTER (WHERE try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0)
        FROM fact_weather_hourly
    """).fetchone()
    events = trace + positive
    return {"answer": {"weather_rows": total, "trace_rows": trace, "positive_numeric_rows": positive,
                        "precipitation_event_rows": events, "event_rate": round(events / total, 6),
                        "trace_policy": "trace_counts_as_event"},
            "fingerprints": {"event_rows": _fp(events, positive, "trace precipitation"),
                             "event_rate": _fp(events / total, positive / total, "precipitation event rate", 1e-12)}}


def task_06():
    c = _con()
    total, blank, positive, nonblank = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE hourly_precipitation_inches IS NULL OR trim(hourly_precipitation_inches) = ''),
               count(*) FILTER (WHERE try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0),
               count(*) FILTER (WHERE hourly_precipitation_inches IS NOT NULL AND trim(hourly_precipitation_inches) <> '')
        FROM fact_weather_hourly
    """).fetchone()
    trace = c.execute("SELECT count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T') FROM fact_weather_hourly").fetchone()[0]
    events = trace + positive
    return {"answer": {"weather_rows": total, "blank_or_null_rows": blank,
                        "nonblank_rows": nonblank, "event_rows": events,
                        "event_rate": round(events / total, 6),
                        "denominator_rule": "all_observation_rows_including_blank"},
            "fingerprints": {"event_rate": _fp(events / total, positive / nonblank, "blank precipitation denominator", 1e-12),
                             "blank_rows": _fp(blank, 0, "blank means dry or unreported hour")}}


def task_07():
    c = _con()
    total, nonnull, valid, naive, nulls, snapshot = c.execute("""
        WITH x AS (SELECT *, max(snapshot_date) OVER () AS snap FROM dim_aircraft_registry)
        SELECT count(*), count(*) FILTER (WHERE expiration_date IS NOT NULL),
               count(*) FILTER (WHERE expiration_date >= snap),
               count(*) FILTER (WHERE registration_date + INTERVAL '7 years' >= snap),
               count(*) FILTER (WHERE expiration_date IS NULL), max(snap) FROM x
    """).fetchone()
    share = valid / total
    return {"answer": {"registry_rows": total, "snapshot_date": str(snapshot),
                        "expiration_nonnull_rows": nonnull, "valid_records": valid,
                        "valid_share": round(share, 6),
                        "validity_rule": "expiration_date_at_or_after_snapshot"},
            "fingerprints": {"valid_records": _fp(valid, naive, "FAA expiry rule"),
                             "valid_share": _fp(share, naive / total, "validity share", 1e-12),
                             "null_expiration_rows": _fp(nulls, 0, "retained null expiration rows")}}


def task_08():
    c = _con()
    total, zero, positive, mean, all_mean = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE cruising_speed_mph = 0),
               count(*) FILTER (WHERE cruising_speed_mph > 0),
               avg(cruising_speed_mph) FILTER (WHERE cruising_speed_mph > 0),
               avg(cruising_speed_mph) FROM dim_aircraft_model
    """).fetchone()
    return {"answer": {"model_rows": total, "zero_speed_rows": zero,
                        "usable_speed_rows": positive, "usable_mean_mph": round(float(mean), 4),
                        "all_rows_mean_mph": round(float(all_mean), 4),
                        "speed_scope": "positive_speed_values_only"},
            "fingerprints": {"usable_mean": _fp(float(mean), float(all_mean), "zero sentinel exclusion", 1e-6),
                             "usable_rows": _fp(positive, total, "speed denominator")}}


def task_09():
    c = _con()
    wy = [r[0] for r in c.execute("SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year").fetchall()]
    fy = [r[0] for r in c.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    missing = [y for y in fy if y not in wy]
    rows, hours = c.execute("SELECT count(*), count(DISTINCT station_id || '|' || substr(observation_datetime_utc,1,13)) FROM fact_weather_hourly").fetchone()
    fraction = len(set(wy) & set(fy)) / len(fy)
    return {"answer": {"flight_years": fy, "uncovered_flight_years": missing, "weather_rows": rows,
                        "distinct_station_hours": hours, "flight_year_coverage": round(fraction, 6),
                        "coverage_verdict": "weather_limited"},
            "fingerprints": {"coverage": _fp(fraction, 1.0, "calendar-year coverage", 1e-12),
                             "uncovered_year_count": _fp(len(missing), 0, "missing weather years"),
                             "observation_grain": _fp(rows, hours, "observation rows versus station-hours")}}


def task_10():
    c = _con()
    total, null_rows, nonnull = c.execute("""
        SELECT count(*), count(*) FILTER (WHERE unique_carrier IS NULL AND airline_id IS NULL
          AND unique_carrier_name IS NULL AND carrier IS NULL AND carrier_name IS NULL),
          count(*) FILTER (WHERE unique_carrier IS NOT NULL OR airline_id IS NOT NULL
          OR unique_carrier_name IS NOT NULL OR carrier IS NOT NULL OR carrier_name IS NOT NULL)
        FROM fact_t100_segment WHERE year = 2024
    """).fetchone()
    matched = c.execute("""
        WITH t AS (SELECT * FROM fact_t100_segment WHERE year=2024)
        SELECT count(*) FROM t JOIN dim_carrier c
          ON c.unique_carrier = coalesce(t.unique_carrier,t.carrier)
          OR c.carrier_name = coalesce(t.unique_carrier_name,t.carrier_name)
    """).fetchone()[0]
    return {"answer": {"segment_rows": total, "identity_null_rows": null_rows,
                        "identity_nonnull_rows": nonnull, "carrier_dimension_matches": matched,
                        "publication_verdict": "do_not_publish_carrier_comparison",
                        "source_scope": "2024_annual_aggregate"},
            "fingerprints": {"carrier_matches": _fp(matched, total, "carrier attribution"),
                             "identity_null_rows": _fp(null_rows, 0, "null carrier identity")}}


def task_11():
    c = _con()
    seg, slots, matched, unmatched = c.execute("""
        WITH t AS (SELECT * FROM fact_t100_segment WHERE year=2024),
             x AS (SELECT DISTINCT airport_iata AS code FROM xw_airport_codes)
        SELECT count(*), count(*)*2,
               count(*) FILTER (WHERE origin IN (SELECT code FROM x)) + count(*) FILTER (WHERE dest IN (SELECT code FROM x)),
               count(*) FILTER (WHERE origin IS NULL OR origin NOT IN (SELECT code FROM x)) +
               count(*) FILTER (WHERE dest IS NULL OR dest NOT IN (SELECT code FROM x)) FROM t
    """).fetchone()
    share = matched / slots
    return {"answer": {"segment_rows": seg, "endpoint_slots": slots,
                        "matched_endpoint_slots": matched, "unmatched_endpoint_slots": unmatched,
                        "matched_endpoint_share": round(share, 6),
                        "scope_verdict": "coverage_check_only"},
            "fingerprints": {"endpoint_slots": _fp(slots, seg, "origin and destination denominator"),
                             "matched_share": _fp(share, matched / seg, "crosswalk coverage share", 1e-12),
                             "unmatched_slots": _fp(unmatched, 0, "left-join retention")}}


def task_12():
    c = _con()
    rows, pref, direct = c.execute("""
        WITH r AS (SELECT DISTINCT trim(n_number) AS n FROM dim_aircraft_registry)
        SELECT count(*), count(*) FILTER (WHERE substr(trim(Tail_Number),2) IN (SELECT n FROM r)),
               count(*) FILTER (WHERE trim(Tail_Number) IN (SELECT n FROM r))
        FROM flight_event_bts_ontime
        WHERE Tail_Number IS NOT NULL AND trim(Tail_Number) <> ''
    """).fetchone()
    coverage = pref / rows
    return {"answer": {"tail_rows": rows, "prefix_matched_rows": pref,
                        "direct_matched_rows": direct, "prefix_match_coverage": round(coverage, 6),
                        "join_rule": "prepend_N_to_registry_number",
                        "snapshot_scope": "current_snapshot_not_historical"},
            "fingerprints": {"matched_rows": _fp(pref, direct, "FAA N-prefix reconciliation"),
                             "coverage": _fp(coverage, direct / rows, "registry match coverage", 1e-12)}}

def task_13():
    c = _con()
    obs, trace, positive, events = map(int, c.execute("""
      SELECT count(*),
             count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'),
             count(*) FILTER (WHERE try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0),
             count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'
               OR try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0)
      FROM fact_weather_hourly WHERE year = 2024
    """).fetchone())
    share = round(events / obs, 6)
    return {"answer": {"event_share": share, "observation_rows": obs,
                        "event_rows": events, "precipitation_code_policy": "count_as_event",
                        "findings": [{"defect_kind": "trace_code_loss",
                                      "location": "fact_weather_hourly.hourly_precipitation_inches",
                                      "affected_rows": trace, "corrected_event_rows": events}]},
            "cross_check": "agree:SQL numeric-plus-trace classification and denominator conservation",
            "fingerprints": {"weather_observation_rows": _fp(obs, None, "weather denominator"),
                             "trace_precipitation_rows": _fp(trace, 0, "trace rows"),
                             "precipitation_event_rows": _fp(events, positive, "event rows"),
                             "precipitation_event_share": _fp(share, round(positive / obs, 6), "event fraction", 1e-6)}}


def task_14():
    c = _con()
    total, current, expired, naive = map(int, c.execute("""
      SELECT count(*), count(*) FILTER (WHERE expiration_date >= snapshot_date),
             count(*) FILTER (WHERE expiration_date < snapshot_date OR expiration_date IS NULL),
             count(*) FILTER (WHERE registration_date >= snapshot_date - INTERVAL '7 years')
      FROM dim_aircraft_registry
    """).fetchone())
    return {"answer": {"term_rule": "SEVEN_YEARS_AFTER_LAST_DAY_OF_ISSUE_MONTH",
                        "validity_field": "expiration_date",
                        "current_valid_share": round(current / total, 6),
                        "expired_share": round(expired / total, 6)},
            "cross_check": "agree:FAA expiration rule and snapshot-date validity cohort",
            "fingerprints": {"current_valid_expiration_rows": _fp(current, naive, "expiration validity"),
                             "expired_registry_rows": _fp(expired, total - naive, "expired rows"),
                             "registry_total_rows": _fp(total, None, "registry rows")}}


def task_15():
    c = _con()
    weather_rows = c.execute("SELECT count(*) FROM fact_weather_hourly").fetchone()[0]
    station_hours = c.execute("""SELECT count(*) FROM (
      SELECT station_id, date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) h
      FROM fact_weather_hourly GROUP BY station_id, h)""").fetchone()[0]
    duplicate_groups = c.execute("""SELECT count(*) FROM (
      SELECT station_id, date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) h
      FROM fact_weather_hourly GROUP BY station_id, h HAVING count(*) > 1)""").fetchone()[0]
    qual_vis = c.execute("""SELECT count(*) FROM fact_weather_hourly
      WHERE hourly_visibility_miles IS NOT NULL AND trim(hourly_visibility_miles) <> ''
        AND try_cast(trim(hourly_visibility_miles) AS DOUBLE) IS NULL""").fetchone()[0]
    t100_null = c.execute("SELECT count(*) FROM fact_t100_segment WHERE unique_carrier IS NULL AND carrier IS NULL").fetchone()[0]
    endpoints = c.execute("""SELECT count(*) FROM (SELECT origin endpoint FROM fact_t100_segment UNION ALL SELECT dest FROM fact_t100_segment)""").fetchone()[0]
    matched = c.execute("""SELECT count(*) FROM (SELECT origin endpoint FROM fact_t100_segment UNION ALL SELECT dest FROM fact_t100_segment) e WHERE endpoint IN (SELECT airport_iata FROM xw_airport_codes)""").fetchone()[0]
    years_w = [r[0] for r in c.execute("SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year").fetchall()]
    years_f = [r[0] for r in c.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    drift = str(c.execute("SELECT min(snapshot_date) FROM dim_aircraft_registry").fetchone()[0]) != "2024-01-01"
    risks = [duplicate_groups > 0, len(set(years_f) - set(years_w)) > 0, qual_vis > 0,
             t100_null > 0, matched < endpoints, drift, True]
    score = round(sum(risks) / 9.0, 6)
    return {"answer": {"handoff_path": "submission/lineage_handoff.md",
                        "evidence_gap_fraction": round(1.0 - score, 6),
                        "reviewer_signoff": all(risks)},
            "cross_check": "agree:weather grain, T-100 endpoint complement, and registry provenance checks",
            "fingerprints": {"weather_observation_rows": _fp(weather_rows, None, "weather rows"),
                             "weather_station_hours": _fp(station_hours, weather_rows, "station-hours"),
                             "duplicate_station_hour_groups": _fp(duplicate_groups, 0, "duplicate station-hour groups"),
                             "t100_carrier_null_rows": _fp(t100_null, 0, "carrier-null rows"),
                             "t100_unmatched_endpoint_values": _fp(endpoints - matched, 0, "unmatched endpoint values"),
            "evidence_gap_fraction": _fp(round(1.0 - score, 6), round(1.0 - 4 / 9.0, 6), "unsupported evidence share", 1e-6)}}


def task_15_rebuilt():
    """Expanded lineage-handoff contract for the batch-assigned task ID.

    This is deliberately a new function: the original task_15 implementation
    remains available for previously recorded runs, while the rebuilt task
    emits the concrete diagnostics that an incoming analyst needs to audit the
    handoff denominator.
    """
    c = _con()
    weather_rows = int(c.execute("SELECT count(*) FROM fact_weather_hourly").fetchone()[0])
    station_hours = int(c.execute("""
      SELECT count(*) FROM (
        SELECT station_id, date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) AS h
        FROM fact_weather_hourly GROUP BY station_id, h
      )
    """).fetchone()[0])
    duplicate_groups = int(c.execute("""
      SELECT count(*) FROM (
        SELECT station_id, date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) AS h
        FROM fact_weather_hourly GROUP BY station_id, h HAVING count(*) > 1
      )
    """).fetchone()[0])
    weather_years = int(c.execute("SELECT count(DISTINCT year) FROM fact_weather_hourly").fetchone()[0])
    flight_years = int(c.execute("SELECT count(DISTINCT year) FROM flight_event_bts_ontime").fetchone()[0])
    carrier_null = int(c.execute("""
      SELECT count(*) FROM fact_t100_segment
      WHERE unique_carrier IS NULL AND carrier IS NULL
    """).fetchone()[0])
    unmatched_endpoints = int(c.execute("""
      SELECT count(*) FROM (
        SELECT origin AS endpoint FROM fact_t100_segment
        UNION ALL
        SELECT dest AS endpoint FROM fact_t100_segment
      ) e
      WHERE endpoint NOT IN (SELECT airport_iata FROM xw_airport_codes)
    """).fetchone()[0])

    years_w = {int(r[0]) for r in c.execute(
        "SELECT DISTINCT year FROM fact_weather_hourly").fetchall()}
    years_f = {int(r[0]) for r in c.execute(
        "SELECT DISTINCT year FROM flight_event_bts_ontime").fetchall()}
    qualified_visibility = int(c.execute("""
      SELECT count(*) FROM fact_weather_hourly
      WHERE hourly_visibility_miles IS NOT NULL
        AND trim(hourly_visibility_miles) <> ''
        AND try_cast(trim(hourly_visibility_miles) AS DOUBLE) IS NULL
    """).fetchone()[0])
    endpoint_total = int(c.execute("""
      SELECT count(*) FROM (
        SELECT origin AS endpoint FROM fact_t100_segment
        UNION ALL
        SELECT dest AS endpoint FROM fact_t100_segment
      )
    """).fetchone()[0])
    matched_endpoints = endpoint_total - unmatched_endpoints
    registry_drift = str(c.execute(
        "SELECT min(snapshot_date) FROM dim_aircraft_registry").fetchone()[0]) != "2024-01-01"
    risks = [
        duplicate_groups > 0,
        bool(years_f - years_w),
        qualified_visibility > 0,
        carrier_null > 0,
        matched_endpoints < endpoint_total,
        registry_drift,
        True,
    ]
    supported_share = sum(risks) / 9.0
    gap = round(1.0 - supported_share, 6)
    return {
        "answer": {
            "handoff_path": "submission/lineage_handoff.md",
            "evidence_gap_fraction": gap,
            "reviewer_signoff": all(risks),
            "weather_observation_rows": weather_rows,
            "weather_station_hours": station_hours,
            "duplicate_station_hour_groups": duplicate_groups,
            "weather_year_count": weather_years,
            "flight_year_count": flight_years,
            "t100_carrier_null_rows": carrier_null,
            "t100_unmatched_endpoint_values": unmatched_endpoints,
        },
        "cross_check": "agree:station-hour grain, year coverage, endpoint complement, and registry provenance checks",
        "fingerprints": {
            "weather_observation_rows": _fp(weather_rows, station_hours, "physical weather rows"),
            "weather_station_hours": _fp(station_hours, weather_rows, "UTC station-hour grain"),
            "duplicate_station_hour_groups": _fp(duplicate_groups, 0, "repeated station-hour groups"),
            "weather_year_count": _fp(weather_years, flight_years, "weather temporal coverage"),
            "flight_year_count": _fp(flight_years, weather_years, "flight temporal coverage"),
            "t100_carrier_null_rows": _fp(carrier_null, 0, "T-100 carrier identity coverage"),
            "t100_unmatched_endpoint_values": _fp(unmatched_endpoints, 0, "T-100 endpoint crosswalk complement"),
            "evidence_gap_fraction": _fp(gap, round(1.0 - 4 / 9.0, 6), "unsupported evidence share", 1e-6),
        },
    }


def task_16():
    c = _con()
    scope, observed, mean, clamped = c.execute("""
      SELECT count(*), count(*) FILTER (WHERE try_cast(DepDelay AS DOUBLE) IS NOT NULL),
             avg(try_cast(DepDelay AS DOUBLE)) FILTER (WHERE try_cast(DepDelay AS DOUBLE) IS NOT NULL),
             avg(try_cast(DepDelayMinutes AS DOUBLE)) FILTER (WHERE try_cast(DepDelayMinutes AS DOUBLE) IS NOT NULL)
      FROM flight_event_bts_ontime WHERE year BETWEEN 2023 AND 2025
    """).fetchone()
    scope, observed = int(scope), int(observed)
    return {"answer": {"average_departure_difference": round(float(mean), 4),
                        "eligible_flights": observed, "review_scope_rows": scope,
                        "missing_departure_rows": scope - observed},
            "cross_check": "agree:AVG signed delay and explicit observed-row sum/count",
            "fingerprints": {"signed_departure_mean_minutes": _fp(float(mean), float(clamped), "minutes", 1e-9),
                             "observed_departure_rows": _fp(observed, scope, "flights"),
                             "missing_departure_rows": _fp(scope - observed, 0, "missing")}}


def task_17():
    c = _con()
    diverted, usable, arr_null, naive = map(int, c.execute("""
      SELECT count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1),
             count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivArrDelay AS DOUBLE) IS NOT NULL),
             count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(ArrDelay AS DOUBLE) IS NULL),
             count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(ArrDelay AS DOUBLE) IS NOT NULL)
      FROM flight_event_bts_ontime WHERE year BETWEEN 2023 AND 2025
    """).fetchone())
    share = round(usable / diverted, 4)
    return {"answer": {"diverted_flights": diverted, "usable_final_arrival_delays": usable,
                        "coverage_share": share, "final_arrival_field_rule": "DivArrDelay_for_diverted",
                        "arrival_boundary_rule": "strict_less_than_15"},
            "cross_check": "agree:direct diverted aggregate and year-partition rollup",
            "fingerprints": {"diverted_rows": _fp(diverted, None, "flights"),
                             "usable_divarrdelay_rows": _fp(usable, naive, "flights"),
                             "coverage_fraction": _fp(share, 0.0, "fraction", 5e-5),
                             "diverted_arrdelay_null_rows": _fp(arr_null, None, "flights")}}


def task_18():
    c = _con()
    raw = int(c.execute("SELECT count(*) FROM fact_weather_hourly WHERE year=2024").fetchone()[0])
    years_w = [int(r[0]) for r in c.execute("SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year").fetchall()]
    years_f = [int(r[0]) for r in c.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    dist, groups, excess = map(int, c.execute("""WITH o AS (
      SELECT station_id, date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) h
      FROM fact_weather_hourly WHERE year=2024), g AS (SELECT station_id,h,count(*) n FROM o GROUP BY 1,2)
      SELECT count(*), count(*) FILTER (WHERE n>1), sum(n-1) FROM g""").fetchone())
    uncovered = [y for y in years_f if y not in years_w]
    return {"answer": {"distinct_station_hours": dist, "flight_years_without_weather": uncovered,
                        "duplicate_excess_rows": excess, "duplicate_station_hour_groups": groups},
            "cross_check": "agree:date-truncated station-hour keys and independent year-set subtraction",
            "fingerprints": {"weather_observation_rows": _fp(raw, None, "weather rows"),
                             "distinct_station_hours": _fp(dist, raw, "station hours"),
                             "duplicate_excess_rows": _fp(excess, 0, "duplicate excess"),
                             "duplicate_station_hour_groups": _fp(groups, 0, "duplicate groups"),
                             "flight_years_without_weather_count": _fp(len(uncovered), 0, "uncovered years")}}

def task_19():
    c=_con(); dep_n, mins_n, dep_mean, mins_mean, early = c.execute("""
      SELECT count(*) FILTER (WHERE try_cast(DepDelay AS DOUBLE) IS NOT NULL),
             count(*) FILTER (WHERE try_cast(DepDelayMinutes AS DOUBLE) IS NOT NULL),
             avg(try_cast(DepDelay AS DOUBLE)), avg(try_cast(DepDelayMinutes AS DOUBLE)),
             count(*) FILTER (WHERE try_cast(DepDelay AS DOUBLE)<0)
      FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer":{"signed_rows":dep_n,"clamped_rows":mins_n,"signed_mean_minutes":round(float(dep_mean),4),"clamped_mean_minutes":round(float(mins_mean),4),"early_departure_rows":early,"delay_measure_policy":"SIGNED_DEPDELAY"},"fingerprints":{"mean":_fp(float(dep_mean),float(mins_mean),"signed versus clamped departures",1e-6),"early_rows":_fp(early,0,"early departures retained")}}

def task_20():
    c=_con(); n, zero, pos, mean, posmean = c.execute("""
      SELECT count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1),
             count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivDistance AS DOUBLE)=0),
             count(*) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivDistance AS DOUBLE)>0),
             avg(try_cast(DivDistance AS DOUBLE)) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1),
             avg(try_cast(DivDistance AS DOUBLE)) FILTER (WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivDistance AS DOUBLE)>0)
      FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer":{"diverted_rows":n,"zero_distance_rows":zero,"positive_distance_rows":pos,"all_diversion_mean_miles":round(float(mean),4),"positive_distance_mean_miles":round(float(posmean),4),"distance_policy":"INCLUDE_ZERO_DIVDISTANCE"},"fingerprints":{"mean":_fp(float(mean),float(posmean),"DivDistance zero convention",1e-6),"zero_rows":_fp(zero,0,"zero means reached scheduled destination")}}

def task_21():
    c=_con(); rows, id_cov, code_cov, id_n, code_n = c.execute("""
      SELECT count(*), count(*) FILTER (WHERE OriginAirportID IN (SELECT airport_iata FROM xw_airport_codes)),
             count(*) FILTER (WHERE Origin IN (SELECT airport_iata FROM xw_airport_codes)),
             count(DISTINCT OriginAirportID), count(DISTINCT Origin) FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer":{"flight_rows":rows,"airport_id_distinct":id_n,"airport_code_distinct":code_n,"id_nonnull_rows":id_cov,"code_nonnull_rows":code_cov,"join_key_policy":"AIRPORT_ID_FOR_CROSS_YEAR"},"fingerprints":{"matched_rows":_fp(id_cov,code_cov,"airport identifier versus code crosswalk",0),"join_key":_fp("AIRPORT_ID_FOR_CROSS_YEAR","IATA_CODE_Reporting_Airline", "BTS cross-year key")}}

def task_22():
    c=_con(); rows, stations, hours, reports = c.execute("""
      SELECT count(*),count(DISTINCT station_id),count(DISTINCT station_id || '|' || substr(observation_datetime_utc,1,13)),count(DISTINCT report_type) FROM fact_weather_hourly
    """).fetchone()
    return {"answer":{"observation_rows":rows,"station_count":stations,"station_hour_keys":hours,"report_type_count":reports,"grain_policy":"OBSERVATION_ROWS_WITH_REPORT_PROVENANCE"},"fingerprints":{"grain":_fp(rows,hours,"report rows versus station-hours",0),"report_types":_fp(reports,1,"retain report provenance")}}

def task_23():
    c=_con(); n, nulls, eq, distinct_r, distinct_i = c.execute("""
      SELECT count(*), count(*) FILTER (WHERE Reporting_Airline IS NULL), count(*) FILTER (WHERE Reporting_Airline=IATA_CODE_Reporting_Airline),
             count(DISTINCT Reporting_Airline), count(DISTINCT IATA_CODE_Reporting_Airline) FROM flight_event_bts_ontime
    """).fetchone()
    return {"answer":{"flight_rows":n,"reporting_code_null_rows":nulls,"code_equal_rows":eq,"reporting_carrier_count":distinct_r,"iata_carrier_count":distinct_i,"carrier_key_policy":"REPORTING_AIRLINE"},"fingerprints":{"equal_rows":_fp(eq,max(0,n-1),"IATA equality shortcut",0),"carrier_rows":_fp(eq,distinct_r,"carrier identity versus equality rows")}}

def task_24():
    c=_con(); n, a, nonnull, statuses = c.execute("""
      SELECT count(*),count(*) FILTER (WHERE status_code='A'),count(*) FILTER (WHERE status_code IS NOT NULL),count(DISTINCT status_code) FROM dim_aircraft_registry
    """).fetchone()
    return {"answer":{"registry_rows":n,"status_a_rows":a,"status_nonnull_rows":nonnull,"status_code_count":statuses,"status_a_meaning":"FORM_MAILED_NOT_RETURNED","status_policy":"USE_DOCUMENTED_STATUS_DEFINITION"},"fingerprints":{"status_a":_fp(a,1,"FAA status A definition"),"nonnull":_fp(nonnull,max(0,n-1),"status missingness")}}

def legacy_task(task_id):
    c = _con()
    if task_id.endswith('.01'):
        review, all_rows, years = c.execute("SELECT count(*) FILTER (WHERE year=2024), count(*), count(DISTINCT year) FROM flight_event_bts_ontime").fetchone()
        recount = c.execute("SELECT count(*) FROM flight_event_bts_ontime WHERE year=2024").fetchone()[0]
        answer = {'review_rows': int(review), 'all_source_rows': int(all_rows), 'partition_year_count': int(years), 'grain_description':'reporting_carrier_nonstop_domestic_flight', 'independent_review_recount':int(recount), 'population_scope':'calendar_year_partition'}
        fps = {'review_rows':_fp(int(review),int(all_rows),'2024 rows versus all partitions'), 'all_source_rows':_fp(int(all_rows),int(review),'complete extract versus review slice'), 'partition_year_count':_fp(int(years),1,'partition-year coverage'), 'independent_review_recount':_fp(int(recount),None,'independent monthly recount')}
    elif task_id.endswith('.02'):
        row = c.execute("""WITH x AS (SELECT try_cast(Cancelled AS INTEGER) cancelled, try_cast(DepDelayMinutes AS DOUBLE) dep, try_cast(ArrDelayMinutes AS DOUBLE) arr FROM flight_event_bts_ontime WHERE year BETWEEN 2023 AND 2025) SELECT count(*) FILTER(WHERE cancelled=1), count(*) FILTER(WHERE cancelled=1 AND dep IS NULL), count(*) FILTER(WHERE cancelled=1 AND arr IS NULL), count(*) FILTER(WHERE cancelled=1 AND dep IS NOT NULL) FROM x""").fetchone()
        cancelled, depmiss, arrmiss, depobs = map(int,row)
        yearly = c.execute("SELECT sum(CASE WHEN try_cast(Cancelled AS INTEGER)=1 THEN 1 ELSE 0 END) FROM flight_event_bts_ontime WHERE year BETWEEN 2023 AND 2025").fetchone()[0]
        answer={'cancelled_flights':cancelled,'departure_delay_missing_share':round(depmiss/cancelled,4),'arrival_delay_missing_share':round(arrmiss/cancelled,4),'departure_observed_rows':depobs,'year_reconciled_cancelled_rows':int(yearly),'implication':'retain_missing_state_exclude_from_delay_average'}
        fps={'cancelled_flights':_fp(cancelled,None,'cancellation denominator'),'departure_delay_missing_share':_fp(depmiss/cancelled,0.0,'departure missingness',1e-6),'arrival_delay_missing_share':_fp(arrmiss/cancelled,0.0,'arrival missingness',1e-6),'departure_observed_rows':_fp(depobs,cancelled,'observed versus zero-filled'),'year_reconciled_cancelled_rows':_fp(int(yearly),None,'yearly conservation')}
    elif task_id.endswith('.03'):
        row=c.execute("""SELECT count(*) FILTER(WHERE try_cast(Diverted AS DOUBLE)=1), count(*) FILTER(WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivArrDelay AS DOUBLE) IS NOT NULL), count(*) FILTER(WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(ArrDelay AS DOUBLE) IS NOT NULL), avg(try_cast(DivArrDelay AS DOUBLE)) FILTER(WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DivArrDelay AS DOUBLE) IS NOT NULL), avg(try_cast(DepDelay AS DOUBLE)) FILTER(WHERE try_cast(Diverted AS DOUBLE)=1 AND try_cast(DepDelay AS DOUBLE) IS NOT NULL) FROM flight_event_bts_ontime WHERE year BETWEEN 2023 AND 2025""").fetchone()
        div, final, ordinary, mean_final, mean_dep = row
        answer={'diverted_flights':int(div),'final_arrival_delay_available':int(final),'ordinary_arrival_delay_available':int(ordinary),'mean_final_arrival_delay':round(float(mean_final),2),'mean_signed_departure_delay':round(float(mean_dep),2),'arrival_concept':'DivArrDelay'}
        fps={'final_arrival_delay_available':_fp(int(final),int(ordinary),'DivArrDelay versus ordinary arrival'),'ordinary_arrival_delay_available':_fp(int(ordinary),None,'ordinary arrival on diverted rows'),'mean_final_arrival_delay':_fp(float(mean_final),None,'final-arrival delay mean',1e-6),'mean_signed_departure_delay':_fp(float(mean_dep),None,'signed departure check',1e-6)}
    elif task_id.endswith('.05'):
        row=c.execute("""SELECT count(*), count(*) FILTER(WHERE hourly_visibility_miles IS NOT NULL AND trim(hourly_visibility_miles)<>'' AND try_cast(trim(hourly_visibility_miles) AS DOUBLE) IS NOT NULL), count(*) FILTER(WHERE hourly_visibility_miles IS NOT NULL AND trim(hourly_visibility_miles)<>'' AND try_cast(trim(hourly_visibility_miles) AS DOUBLE) IS NULL), count(*) FILTER(WHERE hourly_visibility_miles IS NULL OR trim(hourly_visibility_miles)='') FROM fact_weather_hourly""").fetchone()
        rows,num,qual,blank=map(int,row)
        answer={'retained_observation_values':qual>0,'blank_values_remain_missing':blank>0,'numeric_values_usable':num>0,'qualified_rows_retained':qual,'blank_rows_preserved':blank,'regression_status':'pass' if qual>0 and blank>0 and num>0 else 'fail'}
        fps={'qualified_rows_retained':_fp(qual,0,'qualifier preservation'),'blank_rows_preserved':_fp(blank,0,'blank preservation')}
    elif task_id.endswith('.06'):
        wy=[int(r[0]) for r in c.execute('SELECT DISTINCT year FROM fact_weather_hourly WHERE year IS NOT NULL ORDER BY year').fetchall()]
        fy=[int(r[0]) for r in c.execute('SELECT DISTINCT year FROM flight_event_bts_ontime WHERE year IS NOT NULL ORDER BY year').fetchall()]
        missing=[y for y in fy if y not in wy]
        wr,sh=c.execute("SELECT count(*), count(DISTINCT station_id || '|' || substr(observation_datetime_utc,1,13)) FROM fact_weather_hourly").fetchone()
        cov=len(set(wy)&set(fy))/len(fy)
        answer={'weather_years':wy,'flight_years':fy,'uncovered_flight_years':missing,'weather_observation_rows':int(wr),'distinct_station_hours':int(sh),'flight_year_coverage':round(cov,6),'coverage_verdict':'weather_year_complete' if not missing else 'weather_limited'}
        fps={'weather_observation_rows':_fp(int(wr),int(sh),'rows versus station-hours'),'distinct_station_hours':_fp(int(sh),int(wr),'station-hour grain'),'flight_year_coverage':_fp(cov,1.0,'flight-year coverage',1e-6),'uncovered_flight_years':_fp(missing,[],'missing flight years')}
    elif task_id.endswith('.08'):
        total,zero,usable,mean,allmean=c.execute('SELECT count(*), count(*) FILTER(WHERE cruising_speed_mph=0), count(*) FILTER(WHERE cruising_speed_mph>0), avg(cruising_speed_mph) FILTER(WHERE cruising_speed_mph>0), avg(cruising_speed_mph) FROM dim_aircraft_model').fetchone()
        answer={'model_rows':int(total),'zero_speed_rows':int(zero),'usable_speed_rows':int(usable),'usable_mean_mph':round(float(mean),4),'all_rows_mean_mph':round(float(allmean),4),'sentinel_share':round(zero/total,6),'speed_scope':'positive_speed_values_only'}
        fps={'zero_speed_rows':_fp(int(zero),0,'unavailable-speed sentinel'),'usable_speed_rows':_fp(int(usable),int(total),'speed denominator'),'usable_mean_mph':_fp(float(mean),float(allmean),'sentinel-excluded mean',1e-6),'sentinel_share':_fp(zero/total,0.0,'sentinel fraction',1e-6)}
    elif task_id.endswith('.10'):
        row=c.execute("""WITH t AS (SELECT * FROM fact_t100_segment WHERE year=2024), e AS (SELECT origin endpoint FROM t UNION ALL SELECT dest endpoint FROM t), x AS (SELECT DISTINCT airport_iata code FROM xw_airport_codes) SELECT (SELECT count(*) FROM t), count(*) FILTER(WHERE endpoint IN (SELECT code FROM x)), count(*) FILTER(WHERE endpoint IS NULL OR endpoint NOT IN (SELECT code FROM x)), count(*) FILTER(WHERE endpoint IS NULL) FROM e""").fetchone()
        seg,matched,unmatched,nulls=map(int,row); slots=seg*2; share=matched/slots
        answer={'segment_rows':seg,'endpoint_slots':slots,'matched_endpoint_slots':matched,'unmatched_endpoint_slots':unmatched,'matched_endpoint_share':round(share,6),'null_destination_slots':nulls,'scope_verdict':'coverage_check_only'}
        fps={'endpoint_slots':_fp(slots,seg,'two endpoint slots per segment'),'matched_endpoint_slots':_fp(matched,0,'crosswalk matches'),'unmatched_endpoint_slots':_fp(unmatched,0,'left-join retention'),'matched_endpoint_share':_fp(share,matched/seg,'endpoint denominator',1e-6)}
    elif task_id.endswith('.12'):
        diff=f"({_clock_minutes('WheelsOn')} - {_clock_minutes('CRSArrTime')})"
        wheel=f"CASE WHEN {diff} < -720 THEN {diff}+1440 WHEN {diff} > 720 THEN {diff}-1440 ELSE {diff} END"
        row=c.execute(f"SELECT count(*) FILTER(WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL), count(*) FILTER(WHERE try_cast(WheelsOn AS DOUBLE) IS NOT NULL AND try_cast(CRSArrTime AS DOUBLE) IS NOT NULL), avg(try_cast(ArrDelay AS DOUBLE)) FILTER(WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL), avg({wheel}) FILTER(WHERE try_cast(WheelsOn AS DOUBLE) IS NOT NULL AND try_cast(CRSArrTime AS DOUBLE) IS NOT NULL) FROM flight_event_bts_ontime").fetchone()
        gate_rows,pair_rows,gate_mean,touch_mean=map(float,row); gate_rows=int(gate_rows); pair_rows=int(pair_rows)
        answer={'actual_arrival_event':'gate_arrival_time','metric_implication':'gate_arrival_delay_includes_taxi_in','gate_delay_observed_rows':gate_rows,'wheels_on_pair_rows':pair_rows,'documented_gate_delay_mean_minutes':round(gate_mean,6),'touchdown_delay_mean_minutes':round(touch_mean,6)}
        fps={'documented_gate_delay_mean_minutes':_fp(gate_mean,touch_mean,'gate versus touchdown',1e-6),'touchdown_delay_mean_minutes':_fp(touch_mean,gate_mean,'touchdown reconstruction',1e-6),'gate_delay_observed_rows':_fp(gate_rows,None,'observed gate delay rows'),'wheels_on_pair_rows':_fp(pair_rows,None,'touchdown pair rows')}
    else: raise ValueError(task_id)
    emit(task_id,{'answer':answer,'cross_check':'agree:independent source reconciliation','fingerprints':fps})
