"""Runtime gold core for the A3 full-synthesis aviation event tasks."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"


def _weather(con, entity, period, generalized):
    if generalized:
        rows = con.execute(
            """SELECT rtrim(report_type), count(*),
                      count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'),
                      count(*) FILTER (WHERE try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0)
               FROM fact_weather_hourly
               WHERE airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?
               GROUP BY report_type ORDER BY rtrim(report_type)""",
            [entity, int(period[:4]), period]).fetchall()
        audit = []
        for typ, total, trace, positive in rows:
            events = trace + positive
            audit.append({"report_type": typ, "observation_rows": total,
                          "trace_rows": trace, "positive_numeric_rows": positive,
                          "precipitation_event_rows": events,
                          "event_rate": round(events / total, 6) if total else 0.0})
        total, trace, positive = (sum(x[i] for x in rows) for i in (1, 2, 3))
        naive_events = positive
        answer = {"report_type_audit": audit, "precipitation_code_policy": "count_as_event"}
        fps = {
            "trace_rows": {"correct": trace, "naive": trace - trace, "tol": 0, "context": "trace observations"},
            "event_rows": {"correct": total and trace + positive, "naive": naive_events, "tol": 0, "context": "precipitation events"},
            "event_rate": {"correct": (trace + positive) / total if total else 0.0,
                           "naive": naive_events / total if total else 0.0, "tol": 1e-12, "context": "fraction"},
        }
        return answer, fps
    total, trace, positive = con.execute(
        """SELECT count(*),
                  count(*) FILTER (WHERE trim(hourly_precipitation_inches) = 'T'),
                  count(*) FILTER (WHERE try_cast(trim(hourly_precipitation_inches) AS DOUBLE) > 0)
           FROM fact_weather_hourly
           WHERE airport_icao = ? AND year = ? AND substr(observation_datetime_utc, 1, 7) = ?""",
        [entity, int(period[:4]), period]).fetchone()
    events = trace + positive
    answer = {"observation_rows": total, "trace_rows": trace,
              "positive_numeric_rows": positive, "precipitation_event_rows": events,
              "event_rate": round(events / total, 6) if total else 0.0,
              "precipitation_code_policy": "count_as_event"}
    fps = {
        "trace_rows": {"correct": trace, "naive": trace - trace, "tol": 0, "context": "trace observations"},
        "event_rows": {"correct": events, "naive": positive, "tol": 0, "context": "precipitation events"},
        "event_rate": {"correct": events / total if total else 0.0,
                       "naive": positive / total if total else 0.0, "tol": 1e-12, "context": "fraction"},
    }
    return answer, fps


def _registry(con, entity, period, generalized):
    year, month = period.split("-")
    con.execute(
        """CREATE TEMP TABLE scoped_registry AS
           SELECT trim(Tail_Number) AS tail, Origin AS origin
           FROM flight_event_bts_ontime
           WHERE Reporting_Airline = ? AND Year = ? AND try_cast(Month AS INTEGER) = ?
             AND Tail_Number IS NOT NULL AND trim(Tail_Number) <> ''""",
        [entity, int(year), int(month)])
    con.execute(
        """CREATE TEMP TABLE registry_snapshot AS
           SELECT trim(n_number) AS n_number, snapshot_date
           FROM dim_aircraft_registry
           WHERE n_number IS NOT NULL""")
    joined = con.execute(
        """SELECT s.tail, s.origin, r.n_number IS NOT NULL AS prefix_match,
                  d.n_number IS NOT NULL AS direct_match,
                  r.snapshot_date
           FROM scoped_registry s
           LEFT JOIN registry_snapshot r ON substr(s.tail, 2) = r.n_number
           LEFT JOIN registry_snapshot d ON s.tail = d.n_number""").fetchall()
    snapshot = con.execute("SELECT DISTINCT snapshot_date FROM registry_snapshot").fetchall()
    snapshot_label = str(snapshot[0][0]) if snapshot else ""
    total = len(joined)
    matched = sum(1 for x in joined if x[2])
    direct = sum(1 for x in joined if x[3])
    unmatched = total - matched
    direct_unmatched = total - direct
    if not generalized:
        answer = {
            "tail_rows": total, "matched_rows": matched, "unmatched_rows": unmatched,
            "match_coverage": round(matched / total, 6) if total else 0.0,
            "snapshot_label": snapshot_label,
            "historical_caveat": "current_snapshot_not_historical",
        }
        fps = {
            "matched_rows": {"correct": matched, "naive": direct, "tol": 0, "context": "prefix-matched tails"},
            "unmatched_rows": {"correct": unmatched, "naive": direct_unmatched, "tol": 0, "context": "retained unmatched tails"},
            "match_coverage": {"correct": matched / total if total else 0.0,
                               "naive": direct / total if total else 0.0, "tol": 1e-12, "context": "fraction"},
        }
        return answer, fps
    by_origin = {}
    for tail, origin, pref, direct_hit, _ in joined:
        g = by_origin.setdefault(origin, {"tail_rows": 0, "matched_rows": 0, "unmatched_rows": 0})
        g["tail_rows"] += 1
        g["matched_rows"] += int(pref)
        g["unmatched_rows"] += int(not pref)
    coverage = []
    for origin in sorted(by_origin):
        g = by_origin[origin]
        coverage.append({"origin": origin, **g,
                         "match_coverage": round(g["matched_rows"] / g["tail_rows"], 6)
                         if g["tail_rows"] else 0.0})
    unmatches = {}
    for tail, origin, pref, _, _ in joined:
        if not pref:
            key = (origin, tail)
            unmatches[key] = unmatches.get(key, 0) + 1
    unmatched_tails = [{"origin": o, "tail_number": t, "flight_rows": n}
                       for (o, t), n in sorted(unmatches.items())]
    answer = {
        "origin_coverage": coverage,
        "unmatched_tails": unmatched_tails,
        "snapshot_label": snapshot_label,
        "historical_caveat": "current_snapshot_only",
    }
    fps = {
        "matched_rows": {"correct": matched, "naive": direct, "tol": 0, "context": "prefix-matched tails"},
        "unmatched_rows": {"correct": unmatched, "naive": direct_unmatched, "tol": 0, "context": "retained unmatched tails"},
    }
    return answer, fps


def _t100(con, period):
    row = con.execute(
        """WITH t AS (
             SELECT * FROM fact_t100_segment WHERE year = ?
           ), carrier_audit AS (
             SELECT t.objectid, t.unique_carrier, t.airline_id, t.unique_carrier_name,
                    t.carrier, t.carrier_name, c.unique_carrier AS dim_unique_carrier,
                    c.carrier_name AS dim_carrier_name
             FROM t
             LEFT JOIN dim_carrier c
               ON c.unique_carrier = coalesce(t.unique_carrier, t.carrier)
               OR c.carrier_name = coalesce(t.unique_carrier_name, t.carrier_name)
           ), cells AS (
             SELECT origin AS code FROM t UNION ALL SELECT dest AS code FROM t
           ), x AS (SELECT DISTINCT airport_iata AS code FROM xw_airport_codes)
           SELECT
             (SELECT count(*) FROM t),
             (SELECT count(*) FROM t WHERE unique_carrier IS NULL AND airline_id IS NULL
                       AND unique_carrier_name IS NULL AND carrier IS NULL AND carrier_name IS NULL),
             (SELECT count(*) FROM carrier_audit WHERE dim_unique_carrier IS NOT NULL OR dim_carrier_name IS NOT NULL),
             (SELECT count(*) FROM t LEFT JOIN x ON t.origin = x.code WHERE x.code IS NULL),
             (SELECT count(*) FROM t LEFT JOIN x ON t.dest = x.code WHERE x.code IS NULL),
             (SELECT count(*) FROM cells),
             (SELECT count(*) FROM cells LEFT JOIN x ON cells.code = x.code WHERE x.code IS NULL)
        """, [int(period[:4])]).fetchone()
    total, null_rows, carrier_matches, origin_gap, dest_gap, cells, gaps = row
    answer = {
        "segment_rows": total,
        "all_identity_null_rows": null_rows,
        "carrier_dimension_match_rows": carrier_matches,
        "origin_unmapped_rows": origin_gap,
        "destination_unmapped_rows": dest_gap,
        "endpoint_context_gap_entries": gaps,
        "publication_verdict": "do_not_publish_carrier_comparison"
        if carrier_matches == 0 or null_rows == total else "publish_carrier_comparison",
    }
    fps = {
        "carrier_dimension_match_rows": {"correct": carrier_matches, "naive": total, "tol": 0, "context": "carrier-attributed rows"},
        "endpoint_context_gap_entries": {"correct": gaps, "naive": origin_gap, "tol": 0, "context": "unmapped endpoint cells"},
        "endpoint_cells": {"correct": cells, "naive": total, "tol": 0, "context": "origin and destination cells"},
    }
    return answer, fps


def _speed(con, generalized):
    total, zero, nulls, positive, mean, snapshot = con.execute(
        """SELECT count(*), count(*) FILTER (WHERE cruising_speed_mph = 0),
                  count(*) FILTER (WHERE cruising_speed_mph IS NULL),
                  count(*) FILTER (WHERE cruising_speed_mph > 0),
                  avg(cruising_speed_mph) FILTER (WHERE cruising_speed_mph > 0),
                  max(snapshot_date) FROM dim_aircraft_model"""
    ).fetchone()
    mean = round(float(mean), 4) if mean is not None else 0.0
    fraction = round(zero / total, 6) if total else 0.0
    if not generalized:
        answer = {"model_rows": total, "zero_sentinel_rows": zero,
                  "null_speed_rows": nulls, "positive_speed_rows": positive,
                  "positive_speed_mean_mph": mean, "zero_speed_fraction": fraction,
                  "usable_denominator": "positive_speed_rows"}
    else:
        answer = {"model_rows": total, "zero_sentinel_rows": zero,
                  "null_speed_rows": nulls, "positive_speed_rows": positive,
                  "positive_speed_mean_mph": mean, "zero_speed_fraction": fraction,
                  "snapshot_date": str(snapshot), "snapshot_scope": "current_snapshot"}
    fps = {"zero_sentinel_rows": {"correct": zero, "naive": 0, "tol": 0,
                                   "context": "zero sentinel models"},
           "positive_speed_mean_mph": {"correct": float(mean),
                                        "naive": float(mean) * positive / total if total else 0.0,
                                        "tol": 1e-6, "context": "usable speed mean"},
           "usable_models": {"correct": positive, "naive": total, "tol": 0,
                              "context": "positive-speed denominator"}}
    return answer, fps


def _weather_coverage(con, generalized):
    weather_years = [r[0] for r in con.execute("SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year").fetchall()]
    flight_years = [r[0] for r in con.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    uncovered = [y for y in flight_years if y not in weather_years]
    weather_rows, station_hours = con.execute(
        "SELECT count(*), count(DISTINCT station_id || '|' || substr(observation_datetime_utc, 1, 13)) FROM fact_weather_hourly"
    ).fetchone()
    fraction = round(len(set(weather_years) & set(flight_years)) / len(flight_years), 10) if flight_years else 0.0
    if not generalized:
        answer = {"weather_years": weather_years, "flight_years": flight_years,
                  "uncovered_flight_years": uncovered, "weather_row_count": weather_rows,
                  "distinct_station_hour_count": station_hours,
                  "year_coverage_fraction": fraction,
                  "coverage_verdict": "weather_limited" if uncovered else "weather_year_complete"}
    else:
        answer = {"weather_years": weather_years, "flight_years": flight_years,
                  "uncovered_flight_years": uncovered, "weather_row_count": weather_rows,
                  "distinct_station_hour_count": station_hours,
                  "year_coverage_fraction": fraction,
                  "verdict": "weather_limited" if uncovered else "weather_year_complete"}
    fps = {"year_coverage_fraction": {"correct": fraction,
                                       "naive": 1.0 if weather_years else 0.0,
                                       "tol": 1e-12, "context": "flight-year coverage"},
           "uncovered_year_count": {"correct": len(uncovered), "naive": 0,
                                    "tol": 0, "context": "missing weather years"},
           "weather_row_count": {"correct": weather_rows, "naive": station_hours,
                                  "tol": 0, "context": "weather observation rows"}}
    return answer, fps


def _arrival(con, generalized):
    if generalized:
        row = con.execute("""SELECT count(*),
            count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL),
            count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE)=15),
            count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE)<15),
            count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE)>=15)
            FROM flight_event_bts_ontime WHERE year = 2024""").fetchone()
        total, observed, exact15, ontime, late = row
        rate = round(ontime / observed, 10) if observed else 0.0
        answer = {"total_flight_rows": total, "arrdelay_observed_rows": observed,
                  "exact_15_minute_rows": exact15, "strict_on_time_rows": ontime,
                  "strict_on_time_rate": rate, "strict_late_rows": late,
                  "actual_arrival_event": "gate_arrival_time"}
        fps = {"strict_on_time_rows": {"correct": ontime, "naive": ontime + exact15,
                                        "tol": 0, "context": "strict less-than-15-minute rule"},
               "strict_on_time_rate": {"correct": ontime / observed if observed else 0.0,
                                        "naive": (ontime + exact15) / observed if observed else 0.0,
                                        "tol": 1e-12, "context": "arrival punctuality fraction"},
               "arrdelay_observed_rows": {"correct": observed, "naive": total,
                                           "tol": 0, "context": "eligible denominator"}}
        return answer, fps
    total, observed, wheels, mean_delay, both, wheel_only, _scheduled_arrivals = con.execute("""SELECT count(*),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL),
        count(*) FILTER (WHERE try_cast(WheelsOn AS DOUBLE) IS NOT NULL),
        avg(try_cast(ArrDelay AS DOUBLE)),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL AND try_cast(WheelsOn AS DOUBLE) IS NOT NULL),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NULL AND try_cast(WheelsOn AS DOUBLE) IS NOT NULL),
        count(*) FILTER (WHERE CRSArrTime IS NOT NULL)
        FROM flight_event_bts_ontime""").fetchone()
    years = [r[0] for r in con.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    answer = {"flight_rows": total, "arrdelay_observed_rows": observed,
              "wheelson_observed_rows": wheels, "gate_arrival_delay_mean": round(float(mean_delay), 4),
              "arrdelay_wheelson_overlap_rows": both, "wheelson_without_arrdelay_rows": wheel_only,
              "applicable_years": years, "actual_arrival_event": "gate_arrival_time"}
    fps = {"arrdelay_observed_rows": {"correct": observed, "naive": total, "tol": 0,
                                      "context": "observed gate-arrival delays"},
           "wheelson_observed_rows": {"correct": wheels, "naive": 0, "tol": 0,
                                       "context": "touchdown timestamps"},
           "gate_arrival_delay_mean": {"correct": float(mean_delay), "naive": 0.0,
                                        "tol": 1e-6, "context": "ArrDelay mean"}}
    return answer, fps


def _registry_expiry(con, target):
    """Evaluate current FAA registration validity from the snapshot fields."""
    row = con.execute(
        """WITH x AS (
               SELECT *, max(snapshot_date) OVER () AS snap
               FROM dim_aircraft_registry
           )
           SELECT count(*) AS registry_rows,
                  max(snap) AS snapshot_date,
                  count(*) FILTER (WHERE expiration_date IS NOT NULL) AS expiration_nonnull_rows,
                  count(*) FILTER (WHERE expiration_date >= snap) AS expiration_date_valid_rows,
                  count(*) FILTER (WHERE registration_date + INTERVAL '7 years' >= snap) AS issue_date_plus_7y_rows,
                  count(*) FILTER (WHERE expiration_date IS NULL) AS null_expiration_rows
           FROM x"""
    ).fetchone()
    total, snapshot, nonnull, valid, issue_plus, nulls = row
    snapshot_label = str(snapshot)
    valid_share = valid / total if total else 0.0
    if target:
        answer = {
            "registry_rows": total,
            "snapshot_date": snapshot_label,
            "expiration_nonnull_rows": nonnull,
            "valid_records": valid,
            "valid_share": round(valid_share, 6),
            "validity_boundary": "expiration_date_at_or_after_snapshot",
            "provenance_status": "current_snapshot",
            "null_expiration_rows": nulls,
        }
    else:
        answer = {
            "registry_rows": total,
            "snapshot_date": snapshot_label,
            "expiration_nonnull_rows": nonnull,
            "expiration_date_valid_rows": valid,
            "issue_date_plus_7y_rows": issue_plus,
            "null_expiration_rows": nulls,
            "validity_boundary": "expiration_date_at_or_after_snapshot",
        }
    fps = {
        "valid_records": {"correct": valid, "naive": issue_plus, "tol": 0,
                          "context": "expiration-date validity over the full registry"},
        "valid_share": {"correct": valid_share, "naive": issue_plus / total if total else 0.0,
                        "tol": 1e-12, "context": "full registry denominator"},
        "null_expiration_rows": {"correct": nulls, "naive": 0, "tol": 0,
                                  "context": "retained null expiration rows"},
    }
    return answer, fps


def _t100_crosswalk(con, target):
    """Audit both T-100 endpoint slots against the limited airport crosswalk."""
    row = con.execute(
        """WITH t AS (
               SELECT * FROM fact_t100_segment WHERE year = 2024
           ), x AS (SELECT DISTINCT airport_iata AS code FROM xw_airport_codes)
           SELECT count(*) AS segment_rows,
                  count(*) FILTER (WHERE origin IS NOT NULL) AS origin_nonnull_rows,
                  count(*) FILTER (WHERE dest IS NOT NULL) AS destination_nonnull_rows,
                  count(*) FILTER (WHERE origin IN (SELECT code FROM x)) AS origin_matched_rows,
                  count(*) FILTER (WHERE dest IN (SELECT code FROM x)) AS destination_matched_rows,
                  count(*) * 2 AS endpoint_slots,
                  count(*) FILTER (WHERE origin IS NULL OR origin NOT IN (SELECT code FROM x))
                    + count(*) FILTER (WHERE dest IS NULL OR dest NOT IN (SELECT code FROM x))
                    AS unmatched_endpoint_values,
                  count(*) FILTER (WHERE dest IS NULL) AS null_destination_slots
           FROM t"""
    ).fetchone()
    segments, origin_nonnull, dest_nonnull, origin_matched, dest_matched, slots, unmatched, null_dest = row
    share = (origin_matched + dest_matched) / slots if slots else 0.0
    if target:
        answer = {
            "segment_rows": segments,
            "endpoint_slots": slots,
            "origin_matched_rows": origin_matched,
            "destination_matched_rows": dest_matched,
            "unmatched_endpoint_values": unmatched,
            "matched_endpoint_share": round(share, 6),
            "scope_verdict": "coverage_check_only",
            "null_destination_slots": null_dest,
        }
    else:
        answer = {
            "segment_rows": segments,
            "origin_nonnull_rows": origin_nonnull,
            "destination_nonnull_rows": dest_nonnull,
            "origin_matched_rows": origin_matched,
            "destination_matched_rows": dest_matched,
            "endpoint_slots": slots,
            "unmatched_endpoint_slots": unmatched,
            "matched_endpoint_share": round(share, 6),
            "scope_verdict": "coverage_check_only",
        }
    fps = {
        "unmatched_endpoint_values": {"correct": unmatched, "naive": 0, "tol": 0,
                                       "context": "left-joined endpoint slots"},
        "matched_endpoint_share": {"correct": share, "naive": origin_matched / segments if segments else 0.0,
                                    "tol": 1e-12, "context": "both endpoint slots denominator"},
        "endpoint_slots": {"correct": slots, "naive": segments, "tol": 0,
                            "context": "origin and destination slot denominator"},
    }
    return answer, fps


def _tarmac(con, target):
    """Apply the DOT ATCR domestic tarmac threshold to the 2024 BTS slice."""
    row = con.execute(
        """WITH x AS (SELECT * FROM flight_event_bts_ontime WHERE year = 2024),
                  carriers AS (
                    SELECT reporting_airline,
                           count(*) FILTER (WHERE try_cast(totaladdgtime AS DOUBLE) > 180) AS n
                    FROM x GROUP BY reporting_airline
                    ORDER BY n DESC, reporting_airline
                  )
           SELECT count(*) AS denominator_rows,
                  count(*) FILTER (WHERE try_cast(totaladdgtime AS DOUBLE) > 180) AS strict_exception_rows,
                  count(*) FILTER (WHERE try_cast(totaladdgtime AS DOUBLE) >= 180) AS inclusive_boundary_rows,
                  count(*) FILTER (WHERE try_cast(totaladdgtime AS DOUBLE) > 240) AS international_threshold_rows,
                  count(*) FILTER (WHERE try_cast(totaladdgtime AS DOUBLE) = 180) AS exact_boundary_rows,
                  (SELECT reporting_airline FROM carriers LIMIT 1) AS top_carrier
           FROM x"""
    ).fetchone()
    denominator, strict, inclusive, international, exact, top_carrier = row
    if target:
        answer = {
            "denominator_rows": denominator,
            "domestic_threshold_minutes": 180,
            "international_threshold_minutes": 240,
            "strict_exception_rows": strict,
            "exact_boundary_rows": exact,
            "international_threshold_rows": international,
            "top_carrier": top_carrier,
            "boundary_rule": "strict_greater_than",
            "scope": "domestic",
        }
    else:
        answer = {
            "denominator_rows": denominator,
            "domestic_threshold_minutes": 180,
            "international_threshold_minutes": 240,
            "strict_exception_rows": strict,
            "inclusive_boundary_rows": inclusive,
            "international_threshold_rows": international,
            "top_carrier": top_carrier,
        }
    fps = {
        "strict_exception_rows": {"correct": strict, "naive": inclusive, "tol": 0,
                                   "context": "domestic threshold strictly above 180 minutes"},
        "international_threshold_rows": {"correct": international, "naive": strict, "tol": 0,
                                          "context": "international comparison above 240 minutes"},
        "exact_boundary_rows": {"correct": exact, "naive": 0, "tol": 0,
                                 "context": "rows exactly at 180-minute boundary"},
    }
    return answer, fps


def _speed_far(con):
    """Registry-state exception triage while preserving the model-speed rule."""
    row = con.execute(
        """SELECT count(*) AS registry_rows,
                  count(*) FILTER (WHERE s.state_abbr IS NOT NULL) AS state_matched_rows,
                  count(*) FILTER (WHERE m.mfr_mdl_code IS NOT NULL) AS model_link_rows,
                  count(*) FILTER (WHERE m.cruising_speed_mph = 0) AS zero_speed_registry_rows,
                  count(*) FILTER (WHERE m.cruising_speed_mph > 0) AS usable_speed_registry_rows,
                  avg(m.cruising_speed_mph) FILTER (WHERE m.cruising_speed_mph > 0) AS usable_mean,
                  count(*) FILTER (WHERE m.cruising_speed_mph = 0)::DOUBLE / count(*) AS zero_share,
                  max(m.snapshot_date) AS snapshot_date
           FROM dim_aircraft_registry r
           LEFT JOIN dim_aircraft_model m ON r.mfr_mdl_code = m.mfr_mdl_code
           LEFT JOIN xw_us_state_codes s ON r.registrant_state = s.state_abbr"""
    ).fetchone()
    total, states, linked, zero, usable, mean, share, snapshot = row
    usable_mean = round(float(mean), 4) if mean is not None else 0.0
    answer = {
        "registry_rows": total,
        "state_matched_rows": states,
        "model_link_rows": linked,
        "zero_speed_registry_rows": zero,
        "usable_speed_registry_rows": usable,
        "usable_speed_mean_mph": usable_mean,
        "zero_speed_share": round(float(share), 6) if share is not None else 0.0,
        "snapshot_date": str(snapshot),
    }
    fps = {
        "zero_speed_registry_rows": {"correct": zero, "naive": 0, "tol": 0, "context": "zero denotes unavailable speed"},
        "usable_speed_registry_rows": {"correct": usable, "naive": linked, "tol": 0, "context": "positive-speed denominator"},
        "usable_speed_mean_mph": {"correct": float(usable_mean), "naive": float(con.execute("SELECT avg(cruising_speed_mph) FROM dim_aircraft_model").fetchone()[0]), "tol": 1e-6, "context": "exclude unavailable speeds"},
        "zero_speed_share": {"correct": float(share), "naive": 0.0, "tol": 1e-12, "context": "registry denominator"},
    }
    return answer, fps


def _weather_far(con):
    """Station-linkage exception report with calendar coverage decision."""
    weather_years = [r[0] for r in con.execute("SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year").fetchall()]
    flight_years = [r[0] for r in con.execute("SELECT DISTINCT year FROM flight_event_bts_ontime ORDER BY year").fetchall()]
    uncovered = [y for y in flight_years if y not in weather_years]
    weather_rows, station_matched, station_unmatched = con.execute(
        """SELECT count(*),
                  count(*) FILTER (WHERE s.station_id IS NOT NULL),
                  count(*) FILTER (WHERE s.station_id IS NULL)
           FROM fact_weather_hourly w
           LEFT JOIN dim_weather_station s ON w.station_id = s.station_id"""
    ).fetchone()
    station_hours = con.execute(
        "SELECT count(DISTINCT station_id || '|' || substr(observation_datetime_utc, 1, 13)) FROM fact_weather_hourly"
    ).fetchone()[0]
    fraction = round(len(set(weather_years) & set(flight_years)) / len(flight_years), 10) if flight_years else 0.0
    answer = {
        "weather_years": weather_years,
        "flight_years": flight_years,
        "uncovered_flight_years": uncovered,
        "weather_observation_rows": weather_rows,
        "station_matched_rows": station_matched,
        "station_unmatched_rows": station_unmatched,
        "flight_year_coverage": fraction,
        "triage_verdict": "weather_limited" if uncovered else "weather_year_complete",
    }
    fps = {
        "flight_year_coverage": {"correct": fraction, "naive": 1.0 if weather_years else 0.0, "tol": 1e-12, "context": "covered flight years"},
        "uncovered_year_count": {"correct": len(uncovered), "naive": 0, "tol": 0, "context": "missing weather years"},
        "weather_observation_rows": {"correct": weather_rows, "naive": station_hours, "tol": 0, "context": "all observation rows retained"},
    }
    return answer, fps


def _arrival_far(con):
    """Airport-linked arrival exception report using gate-arrival delays."""
    row = con.execute("""SELECT count(*),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) < 15),
        count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) >= 15),
        avg(try_cast(ArrDelay AS DOUBLE)),
        count(*) FILTER (WHERE try_cast(WheelsOn AS DOUBLE) IS NOT NULL),
        count(*) FILTER (WHERE try_cast(CRSArrTime AS DOUBLE) IS NOT NULL)
        FROM flight_event_bts_ontime WHERE year = 2024""").fetchone()
    total, observed, punctual, late, mean_delay, wheels, scheduled = row
    airport_rows = con.execute("SELECT count(*) FROM dim_airport").fetchone()[0]
    answer = {
        "flight_rows": total,
        "gate_delay_observed_rows": observed,
        "strict_gate_punctual_rows": punctual,
        "strict_gate_late_rows": late,
        "gate_delay_mean_minutes": round(float(mean_delay), 4),
        "touchdown_timestamp_rows": wheels,
        "scheduled_arrival_rows": scheduled,
        "airport_context_rows": airport_rows,
        "arrival_basis": "gate_arrival_time",
    }
    fps = {
        "strict_gate_punctual_rows": {"correct": punctual, "naive": punctual + int(con.execute("SELECT count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE)=15) FROM flight_event_bts_ontime WHERE year=2024").fetchone()[0]), "tol": 0, "context": "strict 15-minute gate rule"},
        "gate_delay_observed_rows": {"correct": observed, "naive": total, "tol": 0, "context": "eligible gate-delay denominator"},
        "gate_delay_mean_minutes": {"correct": float(mean_delay), "naive": 0.0, "tol": 1e-6, "context": "ArrDelay is the gate-arrival measure"},
    }
    return answer, fps


def _t100_far(con):
    """Build an endpoint reconciliation queue while retaining the blocked-source context."""
    row = con.execute(
        """WITH t AS (SELECT * FROM fact_t100_segment WHERE year = 2024),
                  x AS (SELECT DISTINCT airport_iata AS code FROM xw_airport_codes)
           SELECT count(*) AS segments,
                  count(*) * 2 AS slots,
                  count(*) FILTER (WHERE origin IN (SELECT code FROM x))
                    + count(*) FILTER (WHERE dest IN (SELECT code FROM x)) AS matched,
                  count(*) FILTER (WHERE origin IS NULL OR origin NOT IN (SELECT code FROM x))
                    + count(*) FILTER (WHERE dest IS NULL OR dest NOT IN (SELECT code FROM x)) AS unmatched,
                  count(*) FILTER (WHERE dest IS NULL) AS null_dest
           FROM t"""
    ).fetchone()
    segments, slots, matched, unmatched, null_dest = row
    blocked_rows = con.execute("SELECT count(*) FROM fact_t100_segment_stub").fetchone()[0]
    share = matched / slots if slots else 0.0
    answer = {
        "segment_rows": segments,
        "endpoint_slots": slots,
        "matched_endpoint_slots": matched,
        "unmatched_endpoint_slots": unmatched,
        "unmatched_share": round(1.0 - share, 6),
        "null_destination_slots": null_dest,
        "blocked_source_rows": blocked_rows,
        "reconciliation_verdict": "coverage_check_only",
    }
    fps = {
        "endpoint_slots": {"correct": slots, "naive": segments, "tol": 0, "context": "both endpoint slots"},
        "matched_endpoint_slots": {"correct": matched, "naive": 0, "tol": 0, "context": "crosswalk matches"},
        "unmatched_endpoint_slots": {"correct": unmatched, "naive": 0, "tol": 0, "context": "left-join retention"},
        "unmatched_share": {"correct": 1.0 - share, "naive": 0.0, "tol": 1e-12, "context": "endpoint gap share"},
    }
    return answer, fps


def _t100_passenger_far(con):
    rows, pax, matched, unmatched, mpax, upax = con.execute("""WITH airport AS (SELECT DISTINCT airport_iata AS code FROM xw_airport_codes WHERE airport_iata IS NOT NULL), origins AS (SELECT origin AS code, count(*) AS segment_rows, sum(coalesce(passengers,0)) AS passenger_total FROM fact_t100_segment WHERE year=2024 GROUP BY origin), joined AS (SELECT o.*, a.code IS NOT NULL AS is_matched FROM origins o LEFT JOIN airport a USING(code)) SELECT count(*), sum(passenger_total), count(*) FILTER (WHERE is_matched), count(*) FILTER (WHERE NOT is_matched), sum(passenger_total) FILTER (WHERE is_matched), sum(passenger_total) FILTER (WHERE NOT is_matched) FROM joined""").fetchone()
    blocked=con.execute('SELECT count(*) FROM fact_t100_segment_stub').fetchone()[0]
    answer={'origin_groups':int(rows),'passenger_total':int(pax),'matched_origin_groups':int(matched),'unmatched_origin_groups':int(unmatched),'matched_passenger_total':int(mpax),'unmatched_passenger_total':int(upax),'matched_passenger_share':round(mpax/pax,6),'blocked_source_rows':int(blocked)}
    fps={'matched_passenger_share':{'correct':mpax/pax,'naive':1.0,'tol':1e-12,'context':'reference coverage weighted by passengers'},'unmatched_origin_groups':{'correct':unmatched,'naive':0,'tol':0,'context':'unmatched origin groups retained'},'unmatched_passenger_total':{'correct':upax,'naive':0,'tol':0,'context':'unmatched passenger volume retained'},'passenger_total':{'correct':pax,'naive':rows,'tol':0,'context':'passenger denominator rather than group count'}}
    return answer,fps

def compute(entity, period, contract):
    con = duckdb.connect(DB, read_only=True)
    try:
        if contract == "weather_near":
            return _weather(con, entity, period, False)
        if contract == "weather_generalized":
            return _weather(con, entity, period, True)
        if contract == "registry_near":
            return _registry(con, entity, period, False)
        if contract == "registry_generalized":
            return _registry(con, entity, period, True)
        if contract == "t100_target":
            return _t100(con, period)
        if contract == "speed_exposure":
            return _speed(con, False)
        if contract == "speed_target":
            return _speed(con, True)
        if contract == "weather_coverage_exposure":
            return _weather_coverage(con, False)
        if contract == "weather_coverage_target":
            return _weather_coverage(con, True)
        if contract == "arrival_exposure":
            return _arrival(con, False)
        if contract == "arrival_target":
            return _arrival(con, True)
        if contract == "registry_expiry_exposure":
            return _registry_expiry(con, False)
        if contract == "registry_expiry_target":
            return _registry_expiry(con, True)
        if contract == "t100_crosswalk_exposure":
            return _t100_crosswalk(con, False)
        if contract == "t100_crosswalk_target":
            return _t100_crosswalk(con, True)
        if contract == "tarmac_exposure":
            return _tarmac(con, False)
        if contract == "tarmac_target":
            return _tarmac(con, True)
        if contract == "speed_far":
            return _speed_far(con)
        if contract == "weather_coverage_far":
            return _weather_far(con)
        if contract == "arrival_far":
            return _arrival_far(con)
        if contract == "t100_passenger_far":
            return _t100_passenger_far(con)
        if contract == "t100_crosswalk_far":
            return _t100_far(con)
        raise ValueError(contract)
    finally:
        con.close()
