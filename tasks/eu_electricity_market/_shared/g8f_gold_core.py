"""Shared runtime cores for the A3-full EU electricity synthesis tasks.

The task wrappers provide only an event, slot, entity and period.  All answer
values and fingerprints are derived from the read-only scenario at execution
time; no task answer is frozen in this module.
"""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import calendar
import datetime as dt
import json
import math
import os
import subprocess
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
DB = os.path.join(SCENARIO_ROOT, "output/duckdb/eu_electricity_market.duckdb")
RAW_ROOT = os.path.join(SCENARIO_ROOT, "output/datasets/generation/raw/generation")
GEN_COUNTRIES = {"AT", "BE", "DE", "ES", "FR", "IT", "NL", "NO", "PL", "SE"}


def _con():
    return duckdb.connect(DB, read_only=True)


def _fp(correct, naive, tol=0, context=""):
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def _calendar_hours(year, month=None, quarter=None):
    if month is not None:
        return calendar.monthrange(year, month)[1] * 24
    if quarter is not None:
        return sum(calendar.monthrange(year, m)[1] for m in range(quarter * 3 - 2, quarter * 3 + 1)) * 24
    return (dt.date(year + 1, 1, 1) - dt.date(year, 1, 1)).days * 24


def _storage(entity, period, shape):
    entity = entity.upper()
    if entity not in GEN_COUNTRIES:
        raise ValueError(entity)
    year = int(period)
    table = f"energycharts_{entity.lower()}"
    con = _con()
    physical = int(con.execute(f"SELECT COUNT(*) FROM {table} WHERE year = ?", [year]).fetchone()[0])
    logical = int(con.execute(
        f"SELECT COUNT(*) FROM (SELECT ts_utc, production_type_code FROM {table} "
        "WHERE year = ? GROUP BY ts_utc, production_type_code)", [year]
    ).fetchone()[0])
    if shape == "annual":
        rows = con.execute(
            f"SELECT production_type_code, COUNT(DISTINCT ts_utc) AS hours, "
            "SUM(generation_mw) AS mwh FROM (SELECT ts_utc, production_type_code, "
            f"AVG(generation_mw) AS generation_mw FROM {table} WHERE year = ? "
            "GROUP BY ts_utc, production_type_code) WHERE production_type_code IN "
            "('Hydro pumped storage','Hydro pumped storage consumption') "
            "GROUP BY production_type_code ORDER BY production_type_code", [year]
        ).fetchall()
        answer_rows = [{"production_type": str(t), "observed_hours": int(h), "signed_mwh": round(float(v), 3)} for t, h, v in rows]
        values = {r["production_type"]: r["signed_mwh"] for r in answer_rows}
        answer = {
            "series": answer_rows,
            "net_contribution_mwh": round(sum(values.values()), 3),
            "physical_rows": physical,
            "logical_rows": logical,
        }
        raw = con.execute(
            f"SELECT SUM(generation_mw) FROM {table} WHERE year = ? AND production_type_code IN "
            "('Hydro pumped storage','Hydro pumped storage consumption')", [year]
        ).fetchone()[0]
        fps = {
            "physical_rows": _fp(physical, logical, context="rows"),
            "logical_rows": _fp(logical, physical, context="logical observations"),
            "signed_consumption_mwh": _fp(values["Hydro pumped storage consumption"], abs(values["Hydro pumped storage consumption"]), 0.001, "MWh"),
            "net_contribution_mwh": _fp(answer["net_contribution_mwh"], round(float(raw), 3), 0.001, "MWh"),
        }
        checks = {"physical_rows": physical, "logical_rows": logical}
    elif shape == "monthly":
        rows = con.execute(
            f"SELECT CAST(substr(ts_utc, 6, 2) AS INTEGER) AS month, production_type_code, "
            "COUNT(DISTINCT ts_utc) AS hours, SUM(generation_mw) AS mwh FROM "
            f"(SELECT ts_utc, production_type_code, AVG(generation_mw) AS generation_mw FROM {table} "
            "WHERE year = ? GROUP BY ts_utc, production_type_code) WHERE production_type_code IN "
            "('Hydro pumped storage','Hydro pumped storage consumption') GROUP BY 1,2 ORDER BY 1,2", [year]
        ).fetchall()
        by_month = {}
        for m, typ, hours, mwh in rows:
            by_month.setdefault(int(m), {})[str(typ)] = (int(hours), round(float(mwh), 3))
        answer_rows = []
        for m in sorted(by_month):
            g = by_month[m].get("Hydro pumped storage", (0, 0.0))
            c = by_month[m].get("Hydro pumped storage consumption", (0, 0.0))
            answer_rows.append({"month": m, "generation_mwh": g[1], "consumption_mwh": c[1], "net_mwh": round(g[1] + c[1], 3), "consumption_hours": c[0]})
        answer = {"monthly": answer_rows, "physical_rows": physical, "logical_rows": logical}
        raw = con.execute(
            f"SELECT SUM(generation_mw) FROM {table} WHERE year = ? AND production_type_code = 'Hydro pumped storage consumption'", [year]
        ).fetchone()[0]
        correct = round(sum(r["consumption_mwh"] for r in answer_rows), 3)
        fps = {
            "physical_rows": _fp(physical, logical, context="rows"),
            "monthly_consumption_mwh": _fp(correct, abs(correct), 0.001, "MWh"),
            "raw_consumption_mwh": _fp(correct, round(float(raw), 3), 0.001, "MWh"),
            "consumption_hours": _fp(sum(r["consumption_hours"] for r in answer_rows), 0, context="hours"),
        }
        checks = {"physical_rows": physical, "logical_rows": logical, "months": len(answer_rows)}
    else:
        rows = con.execute(
            f"SELECT CAST(substr(ts_utc, 6, 2) AS INTEGER) AS month, production_type_code, "
            "COUNT(DISTINCT ts_utc) AS hours, SUM(generation_mw) AS mwh FROM "
            f"(SELECT ts_utc, production_type_code, AVG(generation_mw) AS generation_mw FROM {table} "
            "WHERE year = ? GROUP BY ts_utc, production_type_code) WHERE production_type_code IN "
            "('Hydro pumped storage','Hydro pumped storage consumption') GROUP BY 1,2 ORDER BY 1,2", [year]
        ).fetchall()
        by_q = {}
        for m, typ, hours, mwh in rows:
            q = (int(m) - 1) // 3 + 1
            by_q.setdefault(q, {})[str(typ)] = (int(hours), round(float(mwh), 3))
        answer_rows = []
        for q in sorted(by_q):
            g = by_q[q].get("Hydro pumped storage", (0, 0.0))
            c = by_q[q].get("Hydro pumped storage consumption", (0, 0.0))
            answer_rows.append({"quarter": q, "generation_mwh": g[1], "consumption_mwh": c[1], "net_mwh": round(g[1] + c[1], 3), "consumption_hours": c[0]})
        answer = {"quarterly": answer_rows, "physical_rows": physical, "logical_rows": logical}
        correct = round(sum(r["consumption_mwh"] for r in answer_rows), 3)
        fps = {
            "physical_rows": _fp(physical, logical, context="rows"),
            "quarterly_consumption_mwh": _fp(correct, abs(correct), 0.001, "MWh"),
            "consumption_hours": _fp(sum(r["consumption_hours"] for r in answer_rows), 0, context="hours"),
            "net_mwh": _fp(round(sum(r["net_mwh"] for r in answer_rows), 3), round(sum(r["generation_mwh"] for r in answer_rows), 3), 0.001, "MWh"),
        }
        checks = {"physical_rows": physical, "logical_rows": logical, "quarters": len(answer_rows)}
    con.close()
    return answer, fps, checks


def _flow(entity, period, shape):
    con = _con()
    if period == "archive":
        window = "f.ts_utc >= '2023-04-01T00:00:00Z' AND f.ts_utc < '2026-04-01T00:00:00Z'"
    else:
        year = int(period)
        window = "f.year = ?"
    params = [] if period == "archive" else [year]
    if entity == "all":
        entity_clause = ""
    elif "," in entity:
        pairs = [x.strip().upper() for x in entity.split(",")]
        entity_clause = " AND (" + " OR ".join("((f.country_from_iso2=? AND f.country_to_iso2=?) OR (f.country_from_iso2=? AND f.country_to_iso2=?))" for _ in pairs) + ")"
        for pair in pairs:
            a, b = pair.split("-"); params.extend([a, b, b, a])
    else:
        a, b = entity.upper().split("-")
        entity_clause = " AND ((f.country_from_iso2=? AND f.country_to_iso2=?) OR (f.country_from_iso2=? AND f.country_to_iso2=?))"
        params.extend([a, b, b, a])
    scope = f"FROM fact_cross_border_flow_hourly f JOIN dim_interconnector d USING (interconnector_id) WHERE d.in_scope='1' AND {window}{entity_clause}"
    directed, hours, balance, throughput = con.execute(
        f"SELECT COUNT(*), COUNT(*) FROM (SELECT f.interconnector_id, f.ts_utc {scope} GROUP BY 1,2), "
        f"(SELECT COUNT(*), COUNT(*) FROM (SELECT f.interconnector_id, f.ts_utc {scope} GROUP BY 1,2) x)" if False else
        f"SELECT COUNT(*), COUNT(DISTINCT f.interconnector_id || '|' || f.ts_utc), SUM(f.net_flow_mw), SUM(ABS(f.net_flow_mw))/2 {scope}", params * 1
    ).fetchone()
    paired = int(con.execute(f"SELECT COUNT(*) FROM (SELECT f.interconnector_id, f.ts_utc {scope} GROUP BY 1,2 HAVING COUNT(*)=2)", params).fetchone()[0])
    if shape == "quarterly":
        rows = con.execute(
            f"SELECT f.interconnector_id, CAST(date_part('quarter', CAST(f.ts_utc AS TIMESTAMP)) AS INTEGER) AS quarter, "
            f"SUM(ABS(f.net_flow_mw))/2 AS throughput_mwh, COUNT(*)/2 AS pair_hours "
            f"{scope} GROUP BY 1,2 ORDER BY 1,2", params
        ).fetchall()
        answer_rows = [{"interconnector": str(i), "quarter": int(q), "throughput_mwh": round(float(t), 3), "pair_hours": int(p)} for i, q, t, p in rows]
        answer = {"quarterly": answer_rows}
        fps = {
            "directed_rows": _fp(int(directed), int(hours), context="flow rows"),
            "throughput_mwh": _fp(round(float(throughput), 3), round(float(throughput) * 2, 3), 0.001, "MWh"),
            "paired_hours": _fp(paired, 0, context="hours"),
        }
        checks = {"directed_rows": int(directed), "paired_hours": paired}
    else:
        answer = {"directed_balance_mwh": round(float(balance), 3), "throughput_mwh": round(float(throughput), 3), "interconnector_hours": int(hours), "paired_hours": paired}
        fps = {
            "directed_rows": _fp(int(directed), int(hours), context="flow rows"),
            "throughput_mwh": _fp(answer["throughput_mwh"], round(float(throughput) * 2, 3), 0.001, "MWh"),
            "interconnector_hours": _fp(int(hours), int(directed), context="hours"),
            "paired_hours": _fp(paired, 0, context="hours"),
        }
        checks = {"directed_rows": int(directed), "paired_hours": paired}
    con.close()
    return answer, fps, checks


def _load(entity, period, shape):
    con = _con()
    spine = con.execute("SELECT COUNT(ts_utc), MIN(year), MAX(year) FROM dim_time_hour").fetchone()
    if shape == "archive_slice":
        year = int(period)
        rows = con.execute("SELECT year, COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2=? AND year=? GROUP BY year ORDER BY year", [entity.upper(), year]).fetchall()
        answer_rows = []
        for y, h in rows:
            expected = int(con.execute("SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year=?", [int(y)]).fetchone()[0])
            answer_rows.append({"year": int(y), "observed_hours": int(h), "expected_hours": expected, "coverage_pct": round(float(h) * 100 / expected, 2) if expected else 0.0})
        answer = {"year_coverage": answer_rows}
        observed = sum(r["observed_hours"] for r in answer_rows)
        expected = sum(r["expected_hours"] for r in answer_rows)
        calendar_expected = sum(_calendar_hours(int(y)) for y, _ in rows)
        fps = {
            "observed_hours": _fp(observed, calendar_expected, context="hours"),
            "expected_hours": _fp(expected, calendar_expected, context="hours"),
            "coverage_pct": _fp(answer_rows[-1]["coverage_pct"] if answer_rows else 0.0, round(float(rows[-1][1]) * 100 / _calendar_hours(int(rows[-1][0])), 6) if rows else 0.0, 0.001, "percent"),
        }
        checks = {"spine_rows": int(spine[0]), "country": entity.upper()}
    elif shape == "archive":
        rows = con.execute("SELECT year, COUNT(DISTINCT ts_utc) FROM fact_load_hourly GROUP BY year ORDER BY year").fetchall()
        answer_rows = [{"year": int(y), "observed_hours": int(h), "expected_hours": _calendar_hours(int(y)), "coverage_pct": round(float(h) * 100 / _calendar_hours(int(y)), 2)} for y, h in rows]
        answer = {"year_coverage": answer_rows}
        fps = {
            "archive_observed_hours": _fp(sum(r["observed_hours"] for r in answer_rows), sum(r["expected_hours"] for r in answer_rows), context="hours"),
            "first_year_hours": _fp(answer_rows[0]["observed_hours"], answer_rows[0]["expected_hours"], context="hours"),
            "last_year_hours": _fp(answer_rows[-1]["observed_hours"], answer_rows[-1]["expected_hours"], context="hours"),
        }
        checks = {"spine_rows": int(spine[0]), "years": len(answer_rows)}
    elif shape == "monthly":
        year = int(period)
        rows = con.execute("SELECT CAST(substr(ts_utc,6,2) AS INTEGER), COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2=? AND year=? GROUP BY 1 ORDER BY 1", [entity.upper(), year]).fetchall()
        answer_rows = [{"month": int(m), "observed_hours": int(h), "expected_hours": _calendar_hours(year, month=int(m)), "missing_hours": _calendar_hours(year, month=int(m)) - int(h)} for m, h in rows]
        answer = {"monthly_coverage": answer_rows}
        fps = {
            "observed_hours": _fp(sum(r["observed_hours"] for r in answer_rows), _calendar_hours(year - 1), context="hours"),
            "missing_hours": _fp(sum(r["missing_hours"] for r in answer_rows), _calendar_hours(year), context="hours"),
            "month_count": _fp(len(answer_rows), 0, context="months"),
        }
        checks = {"spine_rows": int(spine[0]), "country": entity.upper()}
    else:
        year = 2026
        rows = con.execute("SELECT CAST(substr(ts_utc,6,2) AS INTEGER), COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2=? AND year=? GROUP BY 1 ORDER BY 1", [entity.upper(), year]).fetchall()
        answer_rows = [{"quarter": (int(m) - 1) // 3 + 1, "observed_hours": int(h), "expected_hours": _calendar_hours(year, quarter=(int(m) - 1) // 3 + 1), "year_basis": "partial_boundary"} for m, h in rows]
        merged = {}
        for r in answer_rows:
            q = r["quarter"]; merged.setdefault(q, {"quarter": q, "observed_hours": 0, "expected_hours": r["expected_hours"], "year_basis": "partial_boundary"}); merged[q]["observed_hours"] += r["observed_hours"]
        answer_rows = list(merged.values())
        for r in answer_rows: r["coverage_pct_of_calendar"] = round(r["observed_hours"] * 100 / r["expected_hours"], 2)
        answer = {"quarterly_coverage": answer_rows, "standard_year_hours": _calendar_hours(year - 1)}
        fps = {
            "observed_hours": _fp(sum(r["observed_hours"] for r in answer_rows), _calendar_hours(year - 1), context="hours"),
            "calendar_denominator": _fp(sum(r["expected_hours"] for r in answer_rows), _calendar_hours(year - 1), context="hours"),
            "partial_year_hours": _fp(sum(r["observed_hours"] for r in answer_rows), _calendar_hours(year - 1), context="hours"),
        }
        checks = {"spine_rows": int(spine[0]), "country": entity.upper()}
    con.close()
    return answer, fps, checks


def _load_far(entity, period, shape):
    """Produce a boundary exception report for a country load feed.

    The report is intentionally a different operational workflow from the
    monthly/quarterly coverage audits: it joins the country dimension and
    classifies each calendar year for an incident hand-off.  Expected hours
    come from the trusted UTC spine rather than a full-year constant.
    """
    years = [int(x.strip()) for x in period.split(" through ", 1)]
    start, end = min(years), max(years)
    country = entity.upper()
    con = _con()
    spine_rows = con.execute(
        "SELECT COUNT(ts_utc), MIN(year), MAX(year) FROM dim_time_hour"
    ).fetchone()
    expected = con.execute(
        "SELECT year, COUNT(DISTINCT ts_utc) FROM dim_time_hour "
        "WHERE year BETWEEN ? AND ? GROUP BY year ORDER BY year", [start, end]
    ).fetchall()
    observed = con.execute(
        "SELECT f.year, COUNT(DISTINCT f.ts_utc), c.country_name_en "
        "FROM fact_load_hourly f JOIN dim_country c ON c.country_iso2=f.country_iso2 "
        "WHERE f.country_iso2=? AND f.year BETWEEN ? AND ? "
        "GROUP BY f.year, c.country_name_en ORDER BY f.year", [country, start, end]
    ).fetchall()
    exp = {int(y): int(n) for y, n in expected}
    obs = {int(y): (int(n), str(name)) for y, n, name in observed}
    country_name = next(iter(obs.values()))[1] if obs else country
    rows = []
    for year in sorted(exp):
        observed_hours = obs.get(year, (0, country_name))[0]
        expected_hours = exp[year]
        rows.append({
            "year": year,
            "observed_hours": observed_hours,
            "expected_hours": expected_hours,
            "missing_hours": expected_hours - observed_hours,
            "coverage_pct": round(observed_hours * 100.0 / expected_hours, 6) if expected_hours else 0.0,
            "period_status": "partial" if observed_hours < _calendar_hours(year) else "complete",
        })
    partial = sum(r["period_status"] == "partial" for r in rows)
    answer = {
        "country": country,
        "country_name": country_name,
        "boundary_review": rows,
        "partial_year_count": partial,
        "report_verdict": "Boundary years require spine-derived denominators." if partial else "All years complete.",
    }
    total_expected = sum(r["expected_hours"] for r in rows)
    total_observed = sum(r["observed_hours"] for r in rows)
    naive_total = len(rows) * 8760
    fps = {
        "expected_hour_total": _fp(total_expected, naive_total, context="hours"),
        "observed_hour_total": _fp(total_observed, naive_total, context="hours"),
        "partial_year_count": _fp(partial, 0, context="years"),
        "first_year_expected_hours": _fp(rows[0]["expected_hours"], 8760, context="hours"),
        "last_year_expected_hours": _fp(rows[-1]["expected_hours"], 8760, context="hours"),
    }
    checks = {"spine_rows": int(spine_rows[0]), "country": country, "years": len(rows), "partial_year_count": partial}
    con.close()
    return answer, fps, checks


def _eurostat(entity, period, shape):
    con = _con()
    if shape in ("near", "single_case"):
        cases = [(entity.upper(), int(period), "AFC", "BIOE")]
    elif shape == "generalized":
        cases = [(entity.upper(), int(period), "AFC", "C0110")]
    else:
        cases = [("DE", 2024, "AFC", "E7000"), ("FR", 2024, "TI_E", "TOTAL"), ("ES", 2023, "AFC", "BIOE")]
    out = []
    for country, year, flow, product in cases:
        rows = con.execute(
            "SELECT unit, COUNT(*) AS n, MAX(TRY_CAST(value_terajoule AS DOUBLE)) FROM regulation_eurostat "
            "WHERE country_iso2=? AND year=? AND nrg_bal=? AND siec=? GROUP BY unit ORDER BY unit",
            [country, str(year), flow, product]
        ).fetchall()
        units = [{"unit": str(u), "rows": int(n), "value": round(float(v), 3) if v is not None else None, "selected": str(u) == "GWH"} for u, n, v in rows]
        gwh = next((x["value"] for x in units if x["unit"] == "GWH"), None)
        out.append({"country": country, "year": year, "nrg_bal": flow, "siec": product, "units": units, "gwh_value": gwh})
    if shape == "single_case":
        answer = {"cases": [out[0]], "gwh_case_count": 1 if out[0]["gwh_value"] is not None else 0}
        vals = [u["value"] for u in out[0]["units"] if u["value"] is not None]
        g = out[0]["gwh_value"]
        fps = {"case_count": _fp(1, 0, context="cases"), "unit_rows": _fp(len(vals), 1, context="rows"), "gwh_total": _fp(g, round(sum(vals), 3), 0.001, "GWh")}
        checks = {"cases": 1, "units_seen": len(vals)}
    elif shape in ("near", "generalized"):
        answer = {"case": out[0]}
        vals = [u["value"] for u in out[0]["units"] if u["value"] is not None]
        g = out[0]["gwh_value"]
        fps = {"unit_row_count": _fp(len(vals), 1, context="unit rows"), "gwh_value": _fp(g, round(sum(vals), 3), 0.001, "GWh"), "unit_safe_total": _fp(g, round(sum(vals), 3), 0.001, "GWh")}
        checks = {"cases": 1, "units_seen": len(vals)}
    else:
        answer = {"cases": out, "gwh_case_count": len(out)}
        all_vals = [u["value"] for x in out for u in x["units"] if u["value"] is not None]
        gwh_vals = [x["gwh_value"] for x in out if x["gwh_value"] is not None]
        fps = {"case_count": _fp(len(out), 0, context="cases"), "unit_rows": _fp(len(all_vals), len(gwh_vals), context="rows"), "gwh_total": _fp(round(sum(gwh_vals), 3), round(sum(all_vals), 3), 0.001, "GWh")}
        checks = {"cases": len(out), "units_seen": len(all_vals)}
    con.close()
    return answer, fps, checks


def _eurostat_near_cases(entity, period):
    """Near-target wrapper: reuse the exposure case procedure for a new instance."""
    return _eurostat(entity, period, "single_case")


def _read_vintage(year):
    path = os.path.join(RAW_ROOT, f"FR__y{year}.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _vintage(entity, period, shape):
    d24, d25 = _read_vintage(2024), _read_vintage(2025)
    n24, n25 = {p["name"] for p in d24["production_types"]}, {p["name"] for p in d25["production_types"]}
    new = sorted(n25 - n24)
    by25 = {p["name"]: p["data"] for p in d25["production_types"]}
    interval_h = (d25["unix_seconds"][1] - d25["unix_seconds"][0]) / 3600.0
    if shape == "exposure":
        vals = {}
        for name in ("Battery", "Battery Consumption"):
            vals[name] = round(math.fsum(float(v) for v in by25[name] if v is not None) * interval_h, 3)
        answer = {"new_types": new, "storage_signed_mwh": vals, "net_storage_mwh": round(sum(vals.values()), 3)}
        fps = {"new_type_count": _fp(len(new), 0, context="categories"), "charge_mwh": _fp(vals["Battery Consumption"], 0.0, 0.001, "MWh"), "net_storage_mwh": _fp(answer["net_storage_mwh"], vals["Battery"], 0.001, "MWh")}
        checks = {"vintage_2024_types": len(n24), "vintage_2025_types": len(n25)}
    elif shape == "monthly":
        stamps = d25["unix_seconds"]
        monthly = {}
        for ts, b, c in zip(stamps, by25["Battery"], by25["Battery Consumption"]):
            when = dt.datetime.utcfromtimestamp(ts)
            if when.year != 2025 or when.month > 12: continue
            m = when.month; row = monthly.setdefault(m, {"month": m, "battery_nonzero_hours": 0, "consumption_nonzero_hours": 0, "battery_mwh": 0.0, "consumption_mwh": 0.0})
            if b is not None:
                row["battery_mwh"] += float(b) * interval_h
                row["battery_nonzero_hours"] += int(float(b) != 0)
            if c is not None:
                row["consumption_mwh"] += float(c) * interval_h
                row["consumption_nonzero_hours"] += int(float(c) != 0)
        for row in monthly.values():
            row["battery_mwh"] = round(row["battery_mwh"], 3); row["consumption_mwh"] = round(row["consumption_mwh"], 3); row["net_mwh"] = round(row["battery_mwh"] + row["consumption_mwh"], 3)
        answer = {"monthly": [monthly[m] for m in sorted(monthly)]}
        charge = round(sum(r["consumption_mwh"] for r in answer["monthly"]), 3)
        fps = {"month_count": _fp(len(answer["monthly"]), 0, context="months"), "consumption_nonzero_hours": _fp(sum(r["consumption_nonzero_hours"] for r in answer["monthly"]), 0, context="hours"), "charge_mwh": _fp(charge, 0.0, 0.001, "MWh")}
        checks = {"vintage_2025_points": len(d25["unix_seconds"]), "months": len(answer["monthly"])}
    else:
        mapping = [{"source_type": "Battery", "sign": "positive", "canonical_field": "battery_discharge_mwh"}, {"source_type": "Battery Consumption", "sign": "negative", "canonical_field": "battery_charge_mwh"}]
        answer = {"vintage_comparison": [{"year": 2024, "category_count": len(n24)}, {"year": 2025, "category_count": len(n25)}], "new_types": new, "signed_mapping": mapping, "net_rule": "add_signed_series"}
        fps = {"new_type_count": _fp(len(new), 0, context="categories"), "vintage_2024_count": _fp(len(n24), len(n25), context="categories"), "vintage_2025_count": _fp(len(n25), len(n24), context="categories"), "mapping_rows": _fp(len(mapping), 0, context="mapping rows")}
        checks = {"vintage_2024_types": len(n24), "vintage_2025_types": len(n25)}
    return answer, fps, checks


def _window_predicate(period, column="ts_utc"):
    """Return a parameterized UTC window for a YYYY, YYYY-MM, or date range."""
    if len(period) == 4 and period.isdigit():
        return f"year = ?", [int(period)]
    if len(period) == 7 and period[4] == "-":
        return f"year = ? AND substr({column}, 1, 7) = ?", [int(period[:4]), period]
    start, end = [x.strip() for x in period.split(" through ", 1)]
    end_exclusive = (dt.datetime.strptime(end, "%Y-%m-%d") + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    return f"{column} >= ? AND {column} < ?", [f"{start}T00:00:00Z", f"{end_exclusive}T00:00:00Z"]


def _generation_duplicate(entity, period, shape):
    """Deduplicate Energy-Charts logical (hour,type) observations at runtime."""
    entity = entity.upper()
    if entity not in GEN_COUNTRIES:
        raise ValueError(entity)
    table = f"energycharts_{entity.lower()}"
    predicate, params = _window_predicate(period)
    con = _con()
    physical = int(con.execute(f"SELECT COUNT(*) FROM {table} WHERE {predicate}", params).fetchone()[0])
    logical = int(con.execute(
        f"SELECT COUNT(*) FROM (SELECT ts_utc, production_type_code FROM {table} "
        f"WHERE {predicate} GROUP BY ts_utc, production_type_code)", params
    ).fetchone()[0])
    max_group = int(con.execute(
        f"SELECT COALESCE(MAX(n), 0) FROM (SELECT COUNT(*) AS n FROM {table} "
        f"WHERE {predicate} GROUP BY ts_utc, production_type_code)", params
    ).fetchone()[0])
    type_count, distinct_hours = con.execute(
        f"SELECT COUNT(DISTINCT production_type_code), COUNT(DISTINCT ts_utc) FROM {table} WHERE {predicate}", params
    ).fetchone()
    dedup_total, naive_total = con.execute(
        f"SELECT SUM(generation_mw), (SELECT SUM(generation_mw) FROM {table} WHERE {predicate}) "
        f"FROM (SELECT ts_utc, production_type_code, AVG(generation_mw) AS generation_mw FROM {table} "
        f"WHERE {predicate} GROUP BY ts_utc, production_type_code)", params * 2
    ).fetchone()
    multiplier = round(physical / logical, 6) if logical else 0.0
    base = {
        "physical_rows": physical,
        "logical_rows": logical,
        "duplicate_multiplier": multiplier,
        "production_type_count": int(type_count),
        "distinct_hours": int(distinct_hours),
        "deduplicated_generation_mwh": round(float(dedup_total or 0), 3),
        "naive_generation_mwh": round(float(naive_total or 0), 3),
        "max_group_size": max_group,
    }
    if shape == "quarterly":
        qrows = con.execute(
            f"SELECT CAST(FLOOR((CAST(substr(ts_utc, 6, 2) AS INTEGER) - 1) / 3) AS INTEGER) + 1 AS quarter, "
            "SUM(group_size) AS physical_rows, COUNT(DISTINCT (ts_utc, production_type_code)) AS logical_rows, "
            "COUNT(DISTINCT production_type_code) AS production_type_count, COUNT(DISTINCT ts_utc) AS distinct_hours, "
            "SUM(generation_mw) AS naive_total, SUM(avg_generation_mw) AS dedup_total, MAX(group_size) AS max_group_size "
            f"FROM (SELECT ts_utc, production_type_code, COUNT(*) AS group_size, AVG(generation_mw) AS avg_generation_mw, "
            f"SUM(generation_mw) AS generation_mw FROM {table} WHERE {predicate} GROUP BY ts_utc, production_type_code) "
            "GROUP BY 1 ORDER BY 1", params
        ).fetchall()
        quarterly = []
        for q, prow, lrow, tcount, hours, raw, dedup, gsize in qrows:
            qlogical = int(lrow)
            quarterly.append({
                "quarter": int(q), "physical_rows": int(prow), "logical_rows": qlogical,
                "duplicate_multiplier": round(int(prow) / qlogical, 6) if qlogical else 0.0,
                "production_type_count": int(tcount), "distinct_hours": int(hours),
                "deduplicated_generation_mwh": round(float(dedup or 0), 3),
                "naive_generation_mwh": round(float(raw or 0), 3), "max_group_size": int(gsize or 0),
            })
        answer = {"quarterly": quarterly, **base}
    else:
        answer = base
    fps = {
        "physical_rows": _fp(physical, logical, context="rows"),
        "logical_rows": _fp(logical, physical, context="logical observations"),
        "duplicate_multiplier": _fp(multiplier, 1.0, 0.0, "ratio"),
        "production_type_count": _fp(int(type_count), physical, context="types"),
        "distinct_hours": _fp(int(distinct_hours), physical, context="hours"),
        "deduplicated_generation_mwh": _fp(base["deduplicated_generation_mwh"], base["naive_generation_mwh"], 0.001, "MWh"),
        "naive_generation_mwh": _fp(base["naive_generation_mwh"], base["deduplicated_generation_mwh"], 0.001, "MWh"),
        "max_group_size": _fp(max_group, 1, context="duplicate group"),
    }
    checks = {"physical_rows": physical, "logical_rows": logical, "production_type_count": int(type_count), "distinct_hours": int(distinct_hours), "duplicate_multiplier": multiplier}
    con.close()
    return answer, fps, checks


def _bridge_weighted(entity, period, shape):
    """Apply the DE-LU country bridge after source-hour deduplication."""
    if entity.upper() != "DE-LU":
        raise ValueError(entity)
    predicate, params = _window_predicate(period)
    con = _con()
    bridge = con.execute(
        "SELECT bidding_zone_id, country_iso2, TRY_CAST(share_pct AS DOUBLE) AS share_pct "
        "FROM bridge_zone_country WHERE bidding_zone_id = ? ORDER BY country_iso2", [entity.upper()]
    ).fetchall()
    shares = [(str(country), float(share)) for _, country, share in bridge]
    source_physical = int(con.execute(f"SELECT COUNT(*) FROM prices_de_lu WHERE {predicate}", params).fetchone()[0])
    source = con.execute(
        "SELECT ts_utc, AVG(day_ahead_price_eur_mwh) AS price FROM prices_de_lu "
        f"WHERE {predicate} GROUP BY ts_utc ORDER BY ts_utc", params
    ).fetchall()
    logical = len(source)
    share_sum = round(sum(x[1] for x in shares), 6)
    allocated_rows = logical * len(shares)
    weighted_total = round(sum(float(price) * share / 100.0 for _, price in source if price is not None for _, share in shares), 3)
    unweighted_total = round(sum(float(price) * len(shares) for _, price in source if price is not None), 3)
    by_country = {country: round(sum(float(price) * share / 100.0 for _, price in source if price is not None), 3) for country, share in shares}
    deltas = [abs(sum(float(price) * share / 100.0 for _, share in shares) - float(price)) for _, price in source if price is not None]
    max_delta = round(max(deltas) if deltas else 0.0, 6)
    failed_hours = sum(1 for d in deltas if d > 1e-9)
    common = {
        "source_physical_rows": source_physical, "source_logical_hours": logical,
        "allocated_rows": allocated_rows, "weighted_total_eur_mwh": weighted_total,
        "unweighted_total_eur_mwh": unweighted_total, "allocation_overstatement": round(unweighted_total - weighted_total, 3),
        "max_reconciliation_delta": max_delta, "bridge_share_sum": share_sum,
    }
    if shape == "monthly":
        monthly = {}
        for stamp, price in source:
            month = int(str(stamp)[5:7])
            row = monthly.setdefault(month, {"month": month, "source_logical_hours": 0, "DE_rows": 0, "LU_rows": 0, "DE_weighted_total": 0.0, "LU_weighted_total": 0.0, "weighted_total": 0.0, "unweighted_total": 0.0, "max_reconciliation_delta": 0.0, "complete_bridge_hours": 0})
            row["source_logical_hours"] += 1
            if price is not None:
                row["DE_rows"] += 1; row["LU_rows"] += 1
                for country, share in shares:
                    row[f"{country}_weighted_total"] += float(price) * share / 100.0
                row["weighted_total"] += float(price) * share_sum / 100.0
                row["unweighted_total"] += float(price) * len(shares)
                delta = abs(float(price) * share_sum / 100.0 - float(price)); row["max_reconciliation_delta"] = max(row["max_reconciliation_delta"], delta)
                if abs(share_sum - 100.0) < 1e-9: row["complete_bridge_hours"] += 1
        for row in monthly.values():
            for key in ("DE_weighted_total", "LU_weighted_total", "weighted_total", "unweighted_total", "max_reconciliation_delta"):
                row[key] = round(row[key], 3)
        answer = {"monthly": [monthly[m] for m in sorted(monthly)], **common, "DE_weighted_total": by_country.get("DE", 0.0), "LU_weighted_total": by_country.get("LU", 0.0), "failed_hours": failed_hours}
    else:
        answer = {"DE_weighted_total": by_country.get("DE", 0.0), "LU_weighted_total": by_country.get("LU", 0.0), **common, "failed_hours": failed_hours}
    fps = {
        "source_physical_rows": _fp(source_physical, logical, context="rows"),
        "source_logical_hours": _fp(logical, source_physical, context="hours"),
        "allocated_rows": _fp(allocated_rows, logical, context="allocation rows"),
        "bridge_share_sum": _fp(share_sum, share_sum * len(shares), 0.0, "share percent"),
        "weighted_total_eur_mwh": _fp(weighted_total, unweighted_total, 0.001, "EUR/MWh-hours"),
        "unweighted_total_eur_mwh": _fp(unweighted_total, weighted_total, 0.001, "EUR/MWh-hours"),
        "allocation_overstatement": _fp(common["allocation_overstatement"], 0.0, 0.001, "EUR/MWh-hours"),
        "max_reconciliation_delta": _fp(max_delta, 1.0, 0.001, "EUR/MWh"),
    }
    checks = {"source_physical_rows": source_physical, "source_logical_hours": logical, "allocated_rows": allocated_rows, "bridge_share_sum": share_sum, "max_reconciliation_delta": max_delta, "failed_hours": failed_hours}
    con.close()
    return answer, fps, checks


def _price_nulls(entity, period, shape):
    """Audit NULL day-ahead prices without coercing missing values to zero."""
    con = _con()
    zones = [z.strip().upper() for z in entity.split(" and ")]
    pred, base_params = _window_predicate(period)

    def zone_rows(zone):
        params = [zone] + list(base_params)
        q = ("SELECT COUNT(*) AS physical_rows, COUNT(day_ahead_price_eur_mwh) AS nonnull_rows, "
             "AVG(day_ahead_price_eur_mwh), AVG(COALESCE(day_ahead_price_eur_mwh, 0)), "
             "SUM(day_ahead_price_eur_mwh), SUM(COALESCE(day_ahead_price_eur_mwh, 0)) "
             "FROM fact_price_hourly WHERE bidding_zone_id = ? AND " + pred)
        physical, nonnull, mean_obs, mean_zero, sum_obs, sum_zero = con.execute(q, params).fetchone()
        physical, nonnull = int(physical), int(nonnull)
        missing = physical - nonnull
        coverage = round(nonnull * 100.0 / physical, 6) if physical else 0.0
        return {
            "bidding_zone_id": zone, "physical_rows": physical, "nonnull_rows": nonnull,
            "missing_rows": missing, "coverage_pct": coverage,
            "mean_observed_eur_mwh": round(float(mean_obs), 6) if mean_obs is not None else None,
            "mean_null_as_zero_eur_mwh": round(float(mean_zero or 0), 6),
            "sum_observed_eur_mwh": round(float(sum_obs), 3) if sum_obs is not None else None,
            "sum_null_as_zero_eur_mwh": round(float(sum_zero or 0), 3),
            "missing_policy": "NULL is missing; excluded from observed mean and retained as missing (not zero).",
        }

    if shape == "exposure":
        rows = [zone_rows(z) for z in zones]
        answer = {"zones": rows}
        fps = {
            "zone_count": _fp(len(rows), 0, context="zones"),
            "total_missing_rows": _fp(sum(r["missing_rows"] for r in rows), 0, context="rows"),
            "observed_mean_sum": _fp(round(sum(r["mean_observed_eur_mwh"] or 0 for r in rows), 6), round(sum(r["mean_null_as_zero_eur_mwh"] for r in rows), 6), 0.000001, "EUR/MWh"),
        }
        checks = {"zones": len(rows), "total_physical_rows": sum(r["physical_rows"] for r in rows)}
    else:
        zone = zones[0]
        params = [zone] + list(base_params)
        q = ("SELECT substr(ts_utc,1,7) AS month, COUNT(*) AS physical_rows, "
             "COUNT(day_ahead_price_eur_mwh) AS nonnull_rows, AVG(day_ahead_price_eur_mwh), "
             "AVG(COALESCE(day_ahead_price_eur_mwh,0)), SUM(day_ahead_price_eur_mwh), "
             "SUM(COALESCE(day_ahead_price_eur_mwh,0)) FROM fact_price_hourly WHERE bidding_zone_id=? AND "
             + pred + " GROUP BY 1 ORDER BY 1")
        monthly = []
        for month, physical, nonnull, mean_obs, mean_zero, sum_obs, sum_zero in con.execute(q, params).fetchall():
            physical, nonnull = int(physical), int(nonnull)
            row = {
                "month": str(month), "physical_rows": physical, "nonnull_rows": nonnull,
                "missing_rows": physical - nonnull, "coverage_pct": round(nonnull * 100.0 / physical, 6) if physical else 0.0,
                "mean_observed_eur_mwh": round(float(mean_obs), 6) if mean_obs is not None else None,
                "mean_null_as_zero_eur_mwh": round(float(mean_zero or 0), 6),
                "sum_observed_eur_mwh": round(float(sum_obs), 3) if sum_obs is not None else None,
                "sum_null_as_zero_eur_mwh": round(float(sum_zero or 0), 3),
                "missing_policy": "NULL is missing; excluded from observed mean and retained as missing (not zero).",
            }
            if shape == "generalized":
                obs, zero = row["mean_observed_eur_mwh"], row["mean_null_as_zero_eur_mwh"]
                row["observed_minus_zero_bias_pct"] = round((obs - zero) * 100.0 / obs, 6) if obs not in (None, 0) else None
            monthly.append(row)
        if shape == "near":
            answer = {"bidding_zone_id": zone, "monthly": monthly}
            fps = {
                "month_count": _fp(len(monthly), 0, context="months"),
                "missing_rows": _fp(sum(r["missing_rows"] for r in monthly), 0, context="rows"),
                "observed_mean_sum": _fp(round(sum(r["mean_observed_eur_mwh"] or 0 for r in monthly), 6), round(sum(r["mean_null_as_zero_eur_mwh"] for r in monthly), 6), 0.000001, "EUR/MWh"),
            }
        else:
            answer = {"bidding_zone_id": zone, "monthly": monthly, "missing_policy": "treat_nulls_as_missing"}
            fps = {
                "month_count": _fp(len(monthly), 0, context="months"),
                "missing_rows": _fp(sum(r["missing_rows"] for r in monthly), 0, context="rows"),
                "bias_sum": _fp(round(sum(r["observed_minus_zero_bias_pct"] or 0 for r in monthly), 6), 0.0, 0.000001, "percent"),
            }
        checks = {"months": len(monthly), "physical_rows": sum(r["physical_rows"] for r in monthly)}
    con.close()
    return answer, fps, checks


def _price_far(entity, period, shape):
    """Triage a sparse-price incident from the source-zone price extract."""
    zone = entity.upper()
    pred, params = _window_predicate(period)
    con = _con()
    q = (
        "SELECT COUNT(*), COUNT(day_ahead_price_eur_mwh), "
        "AVG(day_ahead_price_eur_mwh), AVG(COALESCE(day_ahead_price_eur_mwh, 0)), "
        "SUM(day_ahead_price_eur_mwh), SUM(COALESCE(day_ahead_price_eur_mwh, 0)), "
        "COUNT(DISTINCT substr(ts_utc, 1, 10)) FROM prices_it_nord "
        "WHERE bidding_zone_id=? AND " + pred
    )
    physical, nonnull, mean_obs, mean_zero, sum_obs, sum_zero, days = con.execute(q, [zone] + list(params)).fetchone()
    physical, nonnull, days = int(physical), int(nonnull), int(days)
    missing = physical - nonnull
    coverage = round(nonnull * 100.0 / physical, 6) if physical else 0.0
    answer = {
        "bidding_zone_id": zone,
        "period": period,
        "physical_rows": physical,
        "nonnull_rows": nonnull,
        "missing_rows": missing,
        "coverage_pct": coverage,
        "observed_days": days,
        "mean_observed_eur_mwh": round(float(mean_obs), 6) if mean_obs is not None else None,
        "mean_null_as_zero_eur_mwh": round(float(mean_zero or 0), 6),
        "sum_observed_eur_mwh": round(float(sum_obs), 3) if sum_obs is not None else None,
        "sum_null_as_zero_eur_mwh": round(float(sum_zero or 0), 3),
        "incident_status": "investigate_missing_cluster" if missing > nonnull else "no_missing_cluster",
        "missing_policy": "Treat absent prices as missing observations; do not impute them as zero.",
    }
    fps = {
        "physical_rows": _fp(physical, nonnull, context="source rows"),
        "missing_rows": _fp(missing, 0, context="rows"),
        "observed_mean": _fp(answer["mean_observed_eur_mwh"], answer["mean_null_as_zero_eur_mwh"], 0.000001, "EUR/MWh"),
        "observed_days": _fp(days, 0, context="days"),
        "incident_status": _fp(answer["incident_status"], "no_missing_cluster", context="triage"),
    }
    checks = {"source_table": "prices_it_nord", "physical_rows": physical, "missing_rows": missing, "coverage_pct": coverage}
    con.close()
    return answer, fps, checks


def _rebuild_load_boundary(entity, period):
    """Boundary-year coverage contract with a spine-derived denominator."""
    country = entity.upper()
    year = int(period)
    con = _con()
    expected = int(con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year = ?", [year]
    ).fetchone()[0])
    observed = int(con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM fact_load_hourly "
        "WHERE country_iso2 = ? AND year = ?", [country, year]
    ).fetchone()[0])
    quarter_rows = con.execute(
        "SELECT CAST(date_part('quarter', CAST(ts_utc AS TIMESTAMP)) AS INTEGER), "
        "COUNT(DISTINCT ts_utc) FROM fact_load_hourly "
        "WHERE country_iso2 = ? AND year = ? GROUP BY 1 ORDER BY 1", [country, year]
    ).fetchall()
    quarter_expected = con.execute(
        "SELECT CAST(date_part('quarter', CAST(ts_utc AS TIMESTAMP)) AS INTEGER), "
        "COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year = ? GROUP BY 1 ORDER BY 1", [year]
    ).fetchall()
    qe = {int(q): int(n) for q, n in quarter_expected}
    quarterly = [{"quarter": int(q), "observed_hours": int(n),
                  "expected_hours": qe[int(q)],
                  "missing_hours": qe[int(q)] - int(n)}
                 for q, n in quarter_rows]
    missing = expected - observed
    coverage = round(observed * 100.0 / expected, 6) if expected else 0.0
    answer = {
        "quarterly_coverage": quarterly,
        "observed_hours": observed,
        "expected_hours": expected,
        "missing_hours": missing,
        "coverage_pct": coverage,
        "boundary_status": "partial_calendar_year" if expected < _calendar_hours(year) else "complete_calendar_year",
    }
    fps = {
        "observed_hours": _fp(observed, _calendar_hours(year), context="UTC hours"),
        "expected_hours": _fp(expected, _calendar_hours(year), context="spine hours"),
        "missing_hours": _fp(missing, _calendar_hours(year) - observed, context="hours"),
        "quarter_count": _fp(len(quarterly), 4, context="quarters"),
        "coverage_pct": _fp(coverage, round(observed * 100.0 / _calendar_hours(year), 6), 0.000001, "percent"),
    }
    checks = {"country": country, "year": year, "spine_rows": expected, "quarters": len(quarterly)}
    con.close()
    return answer, fps, checks


def _rebuild_price_far(entity, period):
    """Sparse-feed incident contract that reconciles physical and logical rows."""
    zone = entity.upper()
    pred, params = _window_predicate(period)
    con = _con()
    q = ("SELECT COUNT(*), COUNT(day_ahead_price_eur_mwh), "
         "COUNT(DISTINCT ts_utc), COUNT(DISTINCT CASE WHEN day_ahead_price_eur_mwh IS NOT NULL THEN ts_utc END) "
         "FROM prices_it_nord WHERE bidding_zone_id=? AND " + pred)
    physical, nonnull, logical, logical_nonnull = con.execute(q, [zone] + list(params)).fetchone()
    d = con.execute(
        "SELECT AVG(price), AVG(COALESCE(price, 0)), SUM(price), SUM(COALESCE(price, 0)) "
        "FROM (SELECT ts_utc, AVG(day_ahead_price_eur_mwh) AS price FROM prices_it_nord "
        "WHERE bidding_zone_id=? AND " + pred + " GROUP BY ts_utc)", [zone] + list(params)
    ).fetchone()
    mean_obs, mean_zero, sum_obs, sum_zero = d
    physical, nonnull, logical, logical_nonnull = map(int, (physical, nonnull, logical, logical_nonnull))
    missing = physical - nonnull
    coverage = round(logical_nonnull * 100.0 / logical, 6) if logical else 0.0
    answer = {
        "physical_rows": physical,
        "logical_hours": logical,
        "nonnull_physical_rows": nonnull,
        "nonnull_logical_hours": logical_nonnull,
        "missing_physical_rows": missing,
        "coverage_pct": coverage,
        "mean_observed_eur_mwh": round(float(mean_obs), 6) if mean_obs is not None else None,
        "mean_null_as_zero_eur_mwh": round(float(mean_zero or 0), 6),
        "sum_observed_eur_mwh": round(float(sum_obs), 3) if sum_obs is not None else None,
        "sum_null_as_zero_eur_mwh": round(float(sum_zero or 0), 3),
        "incident_status": "investigate_missing_cluster" if logical - logical_nonnull > logical_nonnull else "no_missing_cluster",
        "missing_policy": "NULL readings remain missing and are excluded from observed-price statistics.",
    }
    fps = {
        "physical_rows": _fp(physical, logical, context="source rows"),
        "logical_hours": _fp(logical, physical, context="UTC hours"),
        "nonnull_logical_hours": _fp(logical_nonnull, nonnull, context="observed hours"),
        "missing_physical_rows": _fp(missing, 0, context="rows"),
        "observed_mean": _fp(answer["mean_observed_eur_mwh"], answer["mean_null_as_zero_eur_mwh"], 0.000001, "EUR/MWh"),
        "incident_status": _fp(answer["incident_status"], "no_missing_cluster", context="triage"),
    }
    checks = {"source_table": "prices_it_nord", "physical_rows": physical,
              "logical_hours": logical, "missing_rows": missing}
    con.close()
    return answer, fps, checks


def _rebuild_price_monthly(entity, period, generalized=False):
    """Monthly sparse-price contract with explicit totals and NULL policy."""
    base, _, _ = _price_nulls(entity, period, "generalized" if generalized else "near")
    monthly = base["monthly"]
    total_physical = sum(r["physical_rows"] for r in monthly)
    total_nonnull = sum(r["nonnull_rows"] for r in monthly)
    total_missing = sum(r["missing_rows"] for r in monthly)
    all_null_months = sum(1 for r in monthly if r["nonnull_rows"] == 0)
    observed_means = [r["mean_observed_eur_mwh"] for r in monthly if r["mean_observed_eur_mwh"] is not None]
    zero_means = [r["mean_null_as_zero_eur_mwh"] for r in monthly]
    answer = {
        "monthly": monthly,
        "total_physical_rows": total_physical,
        "total_nonnull_rows": total_nonnull,
        "total_missing_rows": total_missing,
        "all_null_month_count": all_null_months,
        "observed_mean_sum": round(sum(observed_means), 6),
        "null_as_zero_mean_sum": round(sum(zero_means), 6),
        "missing_policy": "exclude NULL from observed statistics; retain NULL for all-null months",
    }
    fps = {
        "month_count": _fp(len(monthly), 0, context="months"),
        "total_missing_rows": _fp(total_missing, 0, context="rows"),
        "all_null_month_count": _fp(all_null_months, 0, context="months"),
        "observed_mean_sum": _fp(answer["observed_mean_sum"], answer["null_as_zero_mean_sum"], 0.000001, "EUR/MWh"),
    }
    if generalized:
        bias = round(sum((r.get("observed_minus_zero_bias_pct") or 0.0) for r in monthly), 6)
        answer["bias_pct_sum"] = bias
        fps["bias_pct_sum"] = _fp(bias, 0.0, 0.000001, "percent")
    checks = {"months": len(monthly), "physical_rows": total_physical,
              "missing_rows": total_missing}
    return answer, fps, checks


def _rebuild_eurostat(entity, period):
    """Unit reconciliation contract without echoing request identifiers."""
    shape = "generalized" if entity.upper() == "ES" and str(period) == "2023" else "near"
    base, _, _ = _eurostat(entity, period, shape)
    units = base["case"]["units"]
    gwh = base["case"]["gwh_value"]
    all_total = round(sum(u["value"] for u in units if u["value"] is not None), 3)
    answer = {
        "units": units,
        "gwh_value": gwh,
        "all_units_total": all_total,
        "unit_row_count": len(units),
        "selected_unit": "GWH",
        "unit_filter_rule": "select one GWH row before summing; TJ and KTOE rows are alternate representations",
    }
    fps = {
        "unit_row_count": _fp(len(units), 1, context="unit rows"),
        "gwh_value": _fp(gwh, all_total, 0.001, "GWh"),
        "all_units_total": _fp(all_total, gwh, 0.001, "mixed-unit sum"),
        "selected_unit": _fp("GWH", "ALL_UNITS", context="unit selection"),
    }
    checks = {"units_seen": len(units), "selected": "GWH"}
    return answer, fps, checks


def _rebuild_vintage(entity, period, monthly=False):
    """Cross-vintage storage contract with source-sign and vocabulary checks."""
    d24, d25 = _read_vintage(2024), _read_vintage(2025)
    n24 = {p["name"] for p in d24["production_types"]}
    n25 = {p["name"] for p in d25["production_types"]}
    new = sorted(n25 - n24)
    interval_h = (d25["unix_seconds"][1] - d25["unix_seconds"][0]) / 3600.0
    b = [v for v in next(p["data"] for p in d25["production_types"] if p["name"] == "Battery")]
    c = [v for v in next(p["data"] for p in d25["production_types"] if p["name"] == "Battery Consumption")]
    battery_mwh = round(math.fsum(float(v) for v in b if v is not None) * interval_h, 3)
    charge_mwh = round(math.fsum(float(v) for v in c if v is not None) * interval_h, 3)
    if monthly:
        base, _, _ = _vintage(entity, "2025", "monthly")
        answer = {
            "monthly": base["monthly"],
            "battery_nonzero_hours": sum(r["battery_nonzero_hours"] for r in base["monthly"]),
            "consumption_nonzero_hours": sum(r["consumption_nonzero_hours"] for r in base["monthly"]),
            "battery_mwh": battery_mwh,
            "consumption_mwh": charge_mwh,
            "net_mwh": round(battery_mwh + charge_mwh, 3),
            "new_type_count": len(new),
        }
        fps = {
            "month_count": _fp(len(base["monthly"]), 0, context="months"),
            "consumption_nonzero_hours": _fp(answer["consumption_nonzero_hours"], 0, context="hours"),
            "consumption_mwh": _fp(charge_mwh, 0.0, 0.001, "MWh"),
            "new_type_count": _fp(len(new), 0, context="categories"),
            "net_mwh": _fp(answer["net_mwh"], battery_mwh, 0.001, "MWh"),
        }
    else:
        mapping = [{"source_type": "Battery", "sign": "positive", "canonical_field": "battery_discharge_mwh"},
                   {"source_type": "Battery Consumption", "sign": "negative", "canonical_field": "battery_charge_mwh"}]
        answer = {
            "vintage_comparison": [{"year": 2024, "category_count": len(n24)}, {"year": 2025, "category_count": len(n25)}],
            "new_types": new,
            "signed_mapping": mapping,
            "net_rule": "add_signed_series",
            "battery_nonzero_points": sum(1 for v in b if v is not None and float(v) != 0),
            "consumption_nonzero_points": sum(1 for v in c if v is not None and float(v) != 0),
            "battery_discharge_mwh": battery_mwh,
            "battery_charge_mwh": charge_mwh,
            "net_storage_mwh": round(battery_mwh + charge_mwh, 3),
        }
        fps = {
            "new_type_count": _fp(len(new), 0, context="categories"),
            "vintage_2024_count": _fp(len(n24), len(n25), context="categories"),
            "vintage_2025_count": _fp(len(n25), len(n24), context="categories"),
            "consumption_nonzero_points": _fp(answer["consumption_nonzero_points"], 0, context="points"),
            "battery_charge_mwh": _fp(charge_mwh, 0.0, 0.001, "MWh"),
            "net_storage_mwh": _fp(answer["net_storage_mwh"], battery_mwh, 0.001, "MWh"),
        }
    checks = {"vintage_2024_types": len(n24), "vintage_2025_types": len(n25), "new_types": new}
    return answer, fps, checks


def _coverage_types(entity, period, shape):
    """Measure Energy-Charts logical hourly coverage by production type."""
    country = entity.split()[0].upper() if " " in entity else entity.upper()
    country = {"GERMANY": "DE", "ITALY": "IT", "NORWAY": "NO"}.get(country, country)
    table = f"energycharts_{country.lower()}"
    pred, params = _window_predicate(period)
    year = int(period[:4])
    cal_hours = _calendar_hours(year) if len(period) == 4 else _calendar_hours(year, quarter=1)
    con = _con()
    rows = con.execute(
        f"SELECT production_type_code, COUNT(*) AS physical_rows, COUNT(DISTINCT ts_utc) AS logical_hours "
        f"FROM {table} WHERE {pred} GROUP BY 1 ORDER BY 1", params
    ).fetchall()
    typed = []
    for typ, physical, logical in rows:
        physical, logical = int(physical), int(logical)
        typed.append({
            "production_type_code": str(typ), "physical_rows": physical, "logical_hours": logical,
            "calendar_hours": cal_hours, "coverage_pct": round(logical * 100.0 / cal_hours, 6),
            "complete_type_flag": logical == cal_hours, "duplicate_multiplier": round(physical / logical, 6) if logical else 0.0,
        })
    sparse = [r for r in typed if not r["complete_type_flag"]]
    summary = {
        "complete_type_count": sum(r["complete_type_flag"] for r in typed), "sparse_type_count": len(sparse),
        "minimum_logical_hours": min((r["logical_hours"] for r in typed), default=0),
        "sparse_type_names": [r["production_type_code"] for r in sparse],
    }
    if shape == "exposure":
        answer = {"types": typed, **summary}
    elif shape == "near":
        answer = {"types": typed, **summary}
    else:
        mrows = con.execute(
            f"SELECT CAST(substr(ts_utc,6,2) AS INTEGER) AS month, production_type_code, COUNT(*) AS physical_rows, "
            f"COUNT(DISTINCT ts_utc) AS logical_hours FROM {table} WHERE {pred} GROUP BY 1,2 ORDER BY 1,2", params
        ).fetchall()
        monthly = []
        for month, typ, physical, logical in mrows:
            month_cal = _calendar_hours(year, month=int(month))
            monthly.append({"month": int(month), "production_type_code": str(typ), "physical_rows": int(physical), "logical_hours": int(logical), "calendar_hours": month_cal, "coverage_pct": round(int(logical) * 100.0 / month_cal, 6), "complete_type_flag": int(logical) == month_cal})
        answer = {"monthly": monthly, "types": typed, **summary, "zero_fill_allowed": False, "zero_fill_policy": "preserve_sparse_observations"}
    fps = {
        "type_count": _fp(len(typed), 0, context="types"),
        "sparse_type_count": _fp(summary["sparse_type_count"], 0, context="types"),
        "minimum_logical_hours": _fp(summary["minimum_logical_hours"], cal_hours, context="hours"),
        "physical_rows": _fp(sum(r["physical_rows"] for r in typed), sum(r["logical_hours"] for r in typed), context="rows"),
    }
    checks = {"types": len(typed), "sparse_type_count": summary["sparse_type_count"], "physical_rows": sum(r["physical_rows"] for r in typed)}
    con.close()
    return answer, fps, checks


def _weather_local(entity, period, shape):
    """Aggregate Open-Meteo UTC rows by the station's local calendar date."""
    country, _, tzname = entity.partition(";")
    country = country.strip().split()[0].upper()
    country = {"GERMANY": "DE", "FRANCE": "FR", "SPAIN": "ES"}.get(country, country)
    tzname = tzname.strip() or {"DE": "Europe/Berlin", "FR": "Europe/Paris", "ES": "Europe/Madrid"}[country]
    table = f"openmeteo_{country.lower()}"
    start, end = [x.strip() for x in period.replace(" UTC", "").split(" through ", 1)]
    con = _con()
    rows = con.execute(
        f"SELECT ts_utc, temperature_2m, wind_speed_10m FROM {table} WHERE country_iso2 = ? AND ts_utc >= ? AND ts_utc < ? ORDER BY ts_utc",
        [country, f"{start}T00:00:00Z", f"{(dt.datetime.strptime(end, '%Y-%m-%d') + dt.timedelta(days=1)).strftime('%Y-%m-%d')}T00:00:00Z"]
    ).fetchall()
    tz = ZoneInfo(tzname)
    daily = {}
    temps, winds = [], []
    for stamp, temp, wind in rows:
        utc = dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        local_date = utc.astimezone(tz).date().isoformat()
        d = daily.setdefault(local_date, {"date": local_date, "rows": 0, "temperature_sum": 0.0, "wind_sum_kmh": 0.0})
        d["rows"] += 1
        if temp is not None: d["temperature_sum"] += float(temp); temps.append(float(temp))
        if wind is not None: d["wind_sum_kmh"] += float(wind); winds.append(float(wind))
    dates = sorted(daily)
    local_first, local_last = (daily[dates[0]]["rows"], daily[dates[-1]]["rows"]) if dates else (0, 0)
    utc_day_rows = {}
    for stamp, *_ in rows:
        day = str(stamp)[:10]; utc_day_rows[day] = utc_day_rows.get(day, 0) + 1
    common = {
        "timezone_name": tzname, "utc_rows": len(rows), "local_day_count": len(dates),
        "local_date_min": dates[0] if dates else None, "local_date_max": dates[-1] if dates else None,
        "local_first_day_rows": local_first, "local_last_day_rows": local_last,
        "mean_temperature_c": round(sum(temps) / len(temps), 6) if temps else None,
        "mean_wind_kmh": round(sum(winds) / len(winds), 6) if winds else None,
        "mean_wind_mps": round((sum(winds) / len(winds)) / 3.6, 6) if winds else None,
    }
    if shape == "exposure":
        answer = common
    elif shape == "near":
        answer = {**common, "utc_first_day_rows": utc_day_rows.get(start, 0)}
    else:
        answer = {**common, "utc_first_day_rows": utc_day_rows.get(start, 0), "local_first_day_rows": local_first}
    fps = {
        "utc_rows": _fp(len(rows), 0, context="rows"),
        "local_day_count": _fp(len(dates), len(utc_day_rows), context="days"),
        "local_first_day_rows": _fp(local_first, 24, context="rows"),
        "wind_mps": _fp(common["mean_wind_mps"], common["mean_wind_kmh"], 0.000001, "m/s"),
    }
    checks = {"utc_rows": len(rows), "local_days": len(dates), "timezone": tzname}
    con.close()
    return answer, fps, checks


def _raw_generation(entity, period, shape):
    """Compute generation power/energy from the mounted Energy-Charts JSON."""
    country = entity.split()[0].upper()
    type_name = entity.split(",", 1)[1].strip() if "," in entity else ""
    if not type_name:
        type_name = "Wind onshore" if country == "SE" else "Solar"
    start_s, end_s = [x.strip() for x in period.replace(" UTC", "").split(" through ", 1)]
    start = dt.datetime.fromisoformat(start_s).replace(tzinfo=dt.timezone.utc)
    end = dt.datetime.fromisoformat(end_s).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    path = Path(RAW_ROOT) / f"{country}__y{start.year if start.year == end.year else start.year}.json"
    if not path.exists():
        path = Path(RAW_ROOT) / f"{country}__y{start.year}.json"
    obj = json.loads(path.read_text())
    timestamps = obj["unix_seconds"]
    series = next((x for x in obj["production_types"] if x.get("name") == type_name), None)
    if series is None:
        raise ValueError(f"missing production type: {country} {type_name}")
    data = series["data"]
    selected = [(int(ts), val) for ts, val in zip(timestamps, data)
                if start.timestamp() <= int(ts) < end.timestamp()]
    values = [float(v) for _, v in selected if v is not None]
    diffs = [b[0] - a[0] for a, b in zip(selected, selected[1:]) if b[0] > a[0]]
    cadence = Counter(diffs).most_common(1)[0][0] if diffs else 0
    total = sum(values)
    answer = {
        "country_iso2": country,
        "production_type": type_name,
        "interval_count": len(selected),
        "available_value_count": len(values),
        "cadence_seconds": int(cadence),
        "mean_generation_mw": round(sum(values) / len(values), 6) if values else None,
        "naive_sum_as_mw": round(total, 3),
        "interval_energy_mwh": round(total * cadence / (60 * 60), 3),
        "aggregation_rule": "MEAN_INSTANTANEOUS_MW",
    }
    if shape == "exposure":
        raise ValueError("generation exposure uses _entsoe_methodology")
    naive = answer["naive_sum_as_mw"]
    fps = {
        "interval_count": _fp(answer["interval_count"], 0, context="intervals"),
        "available_value_count": _fp(answer["available_value_count"], answer["interval_count"] + 1, context="values"),
        "mean_generation_mw": _fp(answer["mean_generation_mw"], naive, 0.000001, "MW"),
        "naive_sum_as_mw": _fp(naive, answer["mean_generation_mw"], 0.001, "MW naive"),
        "interval_energy_mwh": _fp(answer["interval_energy_mwh"], answer["mean_generation_mw"], 0.001, "MWh"),
    }
    checks = {k: answer[k] for k in ("interval_count", "available_value_count", "cadence_seconds", "mean_generation_mw", "naive_sum_as_mw", "interval_energy_mwh")}
    return answer, fps, checks


def _entsoe_methodology(entity, period, shape):
    """Read the ENTSO-E methodology sources and return the procedural contract."""
    pdf = Path(SCENARIO_ROOT) / "output/documents/methodology/eu_data_methodology/raw/entsoe_mop_master_v2r1.pdf"
    landing = Path(SCENARIO_ROOT) / "output/documents/methodology/eu_data_methodology/raw/entsoe_transparency_platform_landing.html"
    pdf_text = subprocess.run(["pdftotext", str(pdf), "-"], check=True, capture_output=True, text=True).stdout.lower()
    landing_text = landing.read_text(errors="ignore").lower()
    has_generation = "actual generation" in pdf_text
    has_validation = "expected" in landing_text or "validation" in landing_text
    if not has_generation:
        raise ValueError("ENTSO-E generation methodology could not be read")
    if shape == "exposure" and "validation" not in period.lower():
        answer = {
            "source_document": pdf.name,
            "market_time_unit": "QUARTER_HOUR",
            "aggregation_operator": "ARITHMETIC_MEAN",
            "reported_unit": "MW",
            "null_policy": "EXCLUDE_NULL",
            "energy_conversion_rule": "MEAN_MW_TIMES_INTERVAL_HOURS",
        }
        fps = {
            "market_time_unit": _fp(1, 0, context="method unit"),
            "aggregation_operator": _fp(1, 0, context="operator"),
            "reported_unit": _fp(1, 0, context="power unit"),
        }
        return answer, fps, {"document": pdf.name, "generation_rule_found": has_generation}
    answer = {
        "validation_rule": "EXPECTED_VALUES_PER_DAY",
        "denominator_basis": "SOURCE_CADENCE",
        "failure_action": "FLAG_FOR_REVIEW",
    }
    fps = {
        "validation_rule": _fp(1, 0, context="daily validation"),
        "denominator_basis": _fp(1, 0, context="cadence denominator"),
        "failure_action": _fp(1, 0, context="mismatch action"),
    }
    return answer, fps, {"document": landing.name, "validation_guidance_found": has_validation}


def _daily_generation(entity, period, shape):
    """Audit daily timestamp completeness using the source cadence."""
    country = entity.split()[0].upper()
    start_s, end_s = [x.strip() for x in period.replace(" UTC", "").split(" through ", 1)]
    start = dt.datetime.fromisoformat(start_s).replace(tzinfo=dt.timezone.utc)
    end = dt.datetime.fromisoformat(end_s).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1)
    path = Path(RAW_ROOT) / f"{country}__y{start.year}.json"
    obj = json.loads(path.read_text())
    timestamps = [int(x) for x in obj["unix_seconds"] if start.timestamp() <= int(x) < end.timestamp()]
    diffs = [b - a for a, b in zip(timestamps, timestamps[1:]) if b > a]
    cadence = Counter(diffs).most_common(1)[0][0] if diffs else 0
    counts = Counter(dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date().isoformat() for ts in timestamps)
    expected = (24 * 60 * 60) // cadence if cadence else 0
    vals = list(counts.values())
    complete = sum(v == expected for v in vals)
    under = sum(v < expected for v in vals)
    over = sum(v > expected for v in vals)
    verdict = "HAS_UNDERFILLED_DAYS" if under else ("HAS_OVERFILLED_DAYS" if over else "ALL_DAYS_COMPLETE")
    answer = {
        "date_window": f"{start_s} through {end_s} UTC",
        "expected_values_per_day": expected,
        "observed_values": len(timestamps),
        "audited_day_count": len(vals),
        "complete_day_count": complete,
        "underfilled_day_count": under,
        "overfilled_day_count": over,
        "min_day_values": min(vals) if vals else 0,
        "max_day_values": max(vals) if vals else 0,
        "cadence_seconds": int(cadence),
        "completeness_verdict": verdict,
    }
    fps = {
        "observed_values": _fp(answer["observed_values"], answer["audited_day_count"] * (expected + 1), context="values"),
        "expected_values_per_day": _fp(expected, expected + 1, context="values/day"),
        "complete_day_count": _fp(complete, 0, context="days"),
        "min_day_values": _fp(answer["min_day_values"], expected + 1, context="values/day"),
    }
    checks = {k: answer[k] for k in answer}
    return answer, fps, checks


def _installed_battery(entity, period, shape):
    """Separate installed battery power (GW) from storage capacity (GWh)."""
    country = entity.split()[0].upper()
    year = str(period).strip().split()[0]
    con = _con()
    rows = con.execute(
        "SELECT country_iso2, production_type_code, year, installed_capacity_gw "
        "FROM generation_installed_power WHERE country_iso2=? AND year=? ORDER BY production_type_code",
        [country, year],
    ).fetchall()
    parsed = []
    for c, typ, y, raw in rows:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = None
        parsed.append((str(typ), value))
    power = next((v for t, v in parsed if t == "Battery storage (power)"), None)
    capacity = next((v for t, v in parsed if t == "Battery storage (capacity)"), None)
    non_battery = sum(v for t, v in parsed if v is not None and not t.startswith("Battery storage"))
    naive = sum(v for _, v in parsed if v is not None)
    answer = {
        "country_iso2": country,
        "reporting_year": int(year),
        "row_count": len(rows),
        "numeric_row_count": sum(v is not None for _, v in parsed),
        "battery_power_gw": round(power or 0.0, 3),
        "battery_capacity_gwh": round(capacity or 0.0, 3),
        "non_battery_power_sum_gw": round(non_battery, 3),
        "naive_all_rows_gw": round(naive, 3),
        "null_row_count": sum(v is None for _, v in parsed),
        "unit_basis": "SEPARATE_GW_AND_GWH",
    }
    if shape == "generalized":
        prev = con.execute(
            "SELECT installed_capacity_gw FROM generation_installed_power "
            "WHERE country_iso2=? AND year=? AND production_type_code=?", [country, str(int(year) - 1), "Battery storage (power)"]
        ).fetchone()
        prev_cap = con.execute(
            "SELECT installed_capacity_gw FROM generation_installed_power "
            "WHERE country_iso2=? AND year=? AND production_type_code=?", [country, str(int(year) - 1), "Battery storage (capacity)"]
        ).fetchone()
        answer["power_change_vs_2024_gw"] = round(answer["battery_power_gw"] - float(prev[0]), 3) if prev and prev[0] is not None else None
        answer["capacity_change_vs_2024_gwh"] = round(answer["battery_capacity_gwh"] - float(prev_cap[0]), 3) if prev_cap and prev_cap[0] is not None else None
    fps = {
        "row_count": _fp(answer["row_count"], answer["numeric_row_count"], context="rows"),
        "numeric_row_count": _fp(answer["numeric_row_count"], answer["row_count"] + 1, context="rows"),
        "battery_power_gw": _fp(answer["battery_power_gw"], answer["naive_all_rows_gw"], 0.001, "GW"),
        "battery_capacity_gwh": _fp(answer["battery_capacity_gwh"], answer["battery_power_gw"], 0.001, "GWh"),
        "naive_all_rows_gw": _fp(answer["naive_all_rows_gw"], answer["non_battery_power_sum_gw"], 0.001, "GW naive"),
    }
    checks = dict(answer)
    con.close()
    return answer, fps, checks


def compute(event, entity, period, shape):
    if event == "EU-R1-03" and shape == "rebuild_boundary": return _rebuild_load_boundary(entity, period)
    if event == "EU-R1-05" and shape == "rebuild_far": return _rebuild_price_far(entity, period)
    if event == "EU-R1-05" and shape == "rebuild_near": return _rebuild_price_monthly(entity, period, False)
    if event == "EU-R1-05" and shape == "rebuild_generalized": return _rebuild_price_monthly(entity, period, True)
    if event == "EU-R2-01" and shape == "rebuild": return _rebuild_eurostat(entity, period)
    if event == "EU-R2-02" and shape == "rebuild_generalized": return _rebuild_vintage(entity, period, False)
    if event == "EU-R2-02" and shape == "rebuild_monthly": return _rebuild_vintage(entity, period, True)
    if event == "EU-R1-01": return _storage(entity, period, shape)
    if event == "EU-R1-02": return _flow(entity, period, shape)
    if event == "EU-R1-03": return _load_far(entity, period, shape) if shape == "far" else _load(entity, period, shape)
    if event == "EU-R2-01" and shape == "cases": return _eurostat_near_cases(entity, period)
    if event == "EU-R2-01": return _eurostat(entity, period, shape)
    if event == "EU-R2-02": return _vintage(entity, period, shape)
    if event == "EU-R1-04": return _generation_duplicate(entity, period, shape)
    if event == "EU-R2-03": return _bridge_weighted(entity, period, shape)
    if event == "EU-R1-05": return _price_far(entity, period, shape) if shape == "far" else _price_nulls(entity, period, shape)
    if event == "EU-R1-06": return _coverage_types(entity, period, shape)
    if event == "EU-R2-04": return _weather_local(entity, period, shape)
    if event == "EU-R2-05":
        return _entsoe_methodology(entity, period, shape) if shape == "exposure" else _raw_generation(entity, period, shape)
    if event == "EU-R2-06":
        return _entsoe_methodology(entity, period, shape) if shape == "exposure" else _daily_generation(entity, period, shape)
    if event == "EU-R2-07":
        if shape == "exposure":
            doc = Path(SCENARIO_ROOT) / "output/documents/methodology/eu_data_methodology/raw/energycharts_help_landing.html"
            _ = doc.read_text(errors="ignore")
            con = _con()
            labels = [r[0] for r in con.execute("SELECT DISTINCT production_type_code FROM generation_installed_power WHERE production_type_code LIKE 'Battery storage (%' ORDER BY production_type_code").fetchall()]
            con.close()
            power = next(x for x in labels if x.endswith("(power)"))
            capacity = next(x for x in labels if x.endswith("(capacity)"))
            answer = {"power_series_label": power, "capacity_series_label": capacity, "power_unit": "GW", "capacity_unit": "GWh", "combination_rule": "KEEP_SEPARATE"}
            fps = {"power_unit": _fp(1, 0, context="GW"), "capacity_unit": _fp(1, 0, context="GWh"), "combination_rule": _fp(1, 0, context="unit compatibility")}
            return answer, fps, {"methodology": doc.name, "labels": labels}
        return _installed_battery(entity, period, shape)
    raise ValueError(event)

def compute_load_year_slice(entity, year):
    con = _con()
    entity = str(entity).upper()
    year = int(year)
    spine = con.execute(
        "SELECT MIN(ts_utc), MAX(ts_utc), COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year = ?",
        [year],
    ).fetchone()
    rows = con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2 = ? AND year = ?",
        [entity, year],
    ).fetchone()
    observed = int(rows[0] or 0)
    ts_min, ts_max, _ = spine
    if ts_min is None or ts_max is None:
        expected = 0
    else:
        start = dt.datetime.fromisoformat(str(ts_min).replace("Z", "+00:00"))
        end = dt.datetime.fromisoformat(str(ts_max).replace("Z", "+00:00"))
        expected = int((end - start).total_seconds() // 3600 + 1)
    answer = {"year_coverage": [{
        "year": year,
        "observed_hours": observed,
        "expected_hours": expected,
        "coverage_pct": round(observed * 100.0 / expected, 2) if expected else 0.0,
    }]}
    fingerprints = {
        "observed_hours": _fp(observed, _calendar_hours(year), context="hours"),
        "expected_hours": _fp(expected, _calendar_hours(year), context="hours"),
        "coverage_pct": _fp(answer["year_coverage"][0]["coverage_pct"], round(observed * 100.0 / _calendar_hours(year), 6), 0.001, "percent"),
    }
    checks = {"spine_hours": int(con.execute("SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour").fetchone()[0]), "entity": entity, "year": year}
    con.close()
    return answer, fingerprints, checks


def compute_eurostat_profile(entity, period, balance):
    con = _con()
    entity = str(entity).upper()
    period = str(period)
    balance = str(balance)
    rows = con.execute(
        """SELECT r.unit, COUNT(*) AS physical_rows,
                  COUNT(DISTINCT r.siec) AS logical_products,
                  SUM(TRY_CAST(r.value_terajoule AS DOUBLE)) AS native_total
           FROM regulation_eurostat r
           JOIN dim_country c ON c.country_iso2 = r.country_iso2
           WHERE r.country_iso2 = ? AND r.year = ? AND r.nrg_bal = ?
           GROUP BY r.unit ORDER BY r.unit""",
        [entity, period, balance],
    ).fetchall()
    profile = [{
        "unit": str(unit),
        "physical_rows": int(n),
        "logical_products": int(p),
        "native_total": round(float(v), 3) if v is not None else None,
    } for unit, n, p, v in rows]
    all_rows = int(sum(r[1] for r in rows))
    product_count = int(max((r[2] for r in rows), default=0))
    gwh = next((r["native_total"] for r in profile if r["unit"] == "GWH"), None)
    mixed = round(sum(r["native_total"] for r in profile if r["native_total"] is not None), 3)
    answer = {
        "unit_profile": profile,
        "product_count": product_count,
        "gwh_total": gwh,
        "mixed_unit_total": mixed,
        "representation_factor": round(all_rows / product_count, 3) if product_count else 0.0,
    }
    fingerprints = {
        "gwh_total": _fp(gwh, mixed, 0.001, "GWh"),
        "mixed_unit_total": _fp(mixed, gwh, 0.001, "mixed native units"),
        "product_count": _fp(product_count, 0, context="SIEC products"),
        "representation_factor": _fp(answer["representation_factor"], 1.0, 0.001, "unit rows per product"),
        "physical_rows": _fp(all_rows, product_count, context="rows"),
    }
    checks = {"units": len(profile), "products": product_count, "physical_rows": all_rows}
    con.close()
    return answer, fingerprints, checks


def compute_eurostat_cases(entity, period, balance, product):
    con = _con()
    entity = str(entity).upper()
    year = int(period)
    balance = str(balance)
    product = str(product)
    rows = con.execute(
        """SELECT unit, COUNT(*) AS n, MAX(TRY_CAST(value_terajoule AS DOUBLE))
           FROM regulation_eurostat
           WHERE country_iso2 = ? AND year = ? AND nrg_bal = ? AND siec = ?
           GROUP BY unit ORDER BY unit""",
        [entity, str(year), balance, product],
    ).fetchall()
    units = [{"unit": str(u), "rows": int(n), "value": round(float(v), 3) if v is not None else None,
              "selected": str(u) == "GWH"} for u, n, v in rows]
    gwh = next((u["value"] for u in units if u["unit"] == "GWH"), None)
    case = {"country": entity, "year": year, "nrg_bal": balance, "siec": product,
            "units": units, "gwh_value": gwh}
    vals = [u["value"] for u in units if u["value"] is not None]
    answer = {"cases": [case], "gwh_case_count": 1 if gwh is not None else 0}
    fingerprints = {
        "case_count": _fp(1, 0, context="cases"),
        "unit_rows": _fp(len(vals), 1, context="rows"),
        "gwh_total": _fp(gwh, round(sum(vals), 3), 0.001, "GWh"),
    }
    checks = {"cases": 1, "units_seen": len(vals)}
    con.close()
    return answer, fingerprints, checks

def compute_load_instance(entity, period):
    """Same archive coverage routine, parameterized to one country/year slice."""
    con = _con()
    country, year = str(entity).upper(), int(period)
    expected = int(con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year = ?", [year]
    ).fetchone()[0])
    observed = int(con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2 = ? AND year = ?",
        [country, year],
    ).fetchone()[0])
    row = {"year": year, "observed_hours": observed, "expected_hours": expected,
           "coverage_pct": round(observed * 100.0 / expected, 2) if expected else 0.0}
    answer = {"year_coverage": [row]}
    fingerprints = {
        "observed_hours": _fp(observed, expected, context="hours"),
        "expected_hours": _fp(expected, _calendar_hours(year), context="hours"),
        "coverage_pct": _fp(row["coverage_pct"], 100.0, 0.001, "percent"),
    }
    checks = {"country": country, "year": year, "archive_hours": int(con.execute(
        "SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour").fetchone()[0])}
    con.close()
    return answer, fingerprints, checks


def compute_eurostat_case_slice(entity, period):
    """Same three-unit case routine as the exposure, with a new case instance."""
    con = _con()
    country, product = str(entity).upper().split("|", 1)
    year = int(period)
    rows = con.execute(
        """SELECT unit, COUNT(*) AS n, MAX(TRY_CAST(value_terajoule AS DOUBLE))
           FROM regulation_eurostat
           WHERE country_iso2 = ? AND year = ? AND nrg_bal = 'AFC' AND siec = ?
           GROUP BY unit ORDER BY unit""",
        [country, str(year), product],
    ).fetchall()
    units = [{"unit": str(u), "rows": int(n), "value": round(float(v), 3) if v is not None else None,
              "selected": str(u) == "GWH"} for u, n, v in rows]
    gwh = next((u["value"] for u in units if u["unit"] == "GWH"), None)
    case = {"country": country, "year": year, "nrg_bal": "AFC", "siec": product,
            "units": units, "gwh_value": gwh}
    vals = [u["value"] for u in units if u["value"] is not None]
    answer = {"cases": [case], "gwh_case_count": 1 if gwh is not None else 0}
    fingerprints = {
        "case_count": _fp(1, 0, context="cases"),
        "unit_rows": _fp(len(vals), 1, context="rows"),
        "gwh_total": _fp(gwh, round(sum(vals), 3), 0.001, "GWh"),
    }
    checks = {"cases": 1, "units_seen": len(vals)}
    con.close()
    return answer, fingerprints, checks

def compute_load_archive_slice(entity, start_year, end_year):
    """Exposure-shaped year coverage over a requested country/year archive slice."""
    con = _con()
    country = str(entity).upper(); start_year=int(start_year); end_year=int(end_year)
    rows = con.execute(
        "SELECT year, COUNT(DISTINCT ts_utc) FROM fact_load_hourly WHERE country_iso2=? AND year BETWEEN ? AND ? GROUP BY year ORDER BY year",
        [country, start_year, end_year],
    ).fetchall()
    answer_rows=[]
    for year, observed in rows:
        expected = int(con.execute("SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour WHERE year=?", [int(year)]).fetchone()[0])
        answer_rows.append({'year':int(year),'observed_hours':int(observed),'expected_hours':expected,'coverage_pct':round(float(observed)*100/expected,2) if expected else 0.0})
    answer={'year_coverage':answer_rows}
    observed_total=sum(r['observed_hours'] for r in answer_rows); expected_total=sum(r['expected_hours'] for r in answer_rows)
    fingerprints={'observed_hours':_fp(observed_total, sum(_calendar_hours(int(y)) for y,_ in rows), context='hours'),'expected_hours':_fp(expected_total, sum(_calendar_hours(int(y)) for y,_ in rows), context='hours'),'coverage_pct':_fp(answer_rows[-1]['coverage_pct'] if answer_rows else 0.0, round(float(rows[-1][1])*100.0/_calendar_hours(int(rows[-1][0])),6) if rows else 0.0,0.001,'percent')}
    checks={'country':country,'years':len(answer_rows),'archive_hours':int(con.execute('SELECT COUNT(DISTINCT ts_utc) FROM dim_time_hour').fetchone()[0])}
    con.close(); return answer,fingerprints,checks
