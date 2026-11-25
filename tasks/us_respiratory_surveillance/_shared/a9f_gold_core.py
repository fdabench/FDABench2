"""Runtime calculators for the eight batch respiratory-surveillance rebuilds.

The calculators deliberately obtain every result from the read-only scenario
warehouse (and, for the policy comparison, the registered PDFs).  The task
wrappers only supply a task selector; request parameters are fixed in the
analyst brief and are therefore not echoed as answer fields.
"""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import re
import subprocess
from pathlib import Path
import duckdb

DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"
PDF_DIR = f"{_DATA_ROOT}/us_respiratory_surveillance/output/documents/public_health_communication/cdc_acip_recommendations/raw"


def _db():
    return duckdb.connect(DB, read_only=True)


def _fp(correct, naive, context, tol=0):
    assert correct != naive
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def weighted_ili():
    c = _db()
    try:
        q = """WITH ranked AS (
          SELECT *, row_number() OVER (
            PARTITION BY state_code, mmwr_year, mmwr_week, age_group_code
            ORDER BY try_cast(issue AS INTEGER) DESC, try_cast(lag AS INTEGER) ASC, issue DESC
          ) rn
          FROM fact_ili_weekly
          WHERE mmwr_year='2025' AND mmwr_week='10' AND age_group_code='total'
            AND state_code NOT LIKE 'HHS%' AND state_code <> 'US'
        )
        SELECT r.state_code, try_cast(r.ili AS DOUBLE), try_cast(p.total_population AS DOUBLE)
        FROM ranked r JOIN dim_acs_population_yearly p
          ON p.state_code=r.state_code AND p.acs_year='2024'
        WHERE r.rn=1 ORDER BY r.state_code"""
        rows = c.execute(q).fetchall()
        n = len(rows)
        pop = sum(float(r[2]) for r in rows)
        weighted = sum(float(r[1]) * float(r[2]) for r in rows) / pop
        unweighted = sum(float(r[1]) for r in rows) / n
        answer = {
            "retained_state_count": n,
            "retained_population_total": int(pop),
            "weighted_ili_pct": round(weighted, 6),
            "unweighted_ili_pct": round(unweighted, 6),
            "weighted_minus_unweighted_pp": round(weighted - unweighted, 6),
            "weighting_basis": "acs_2024_state_population",
        }
        fp = {
            "weighted_ili_pct": _fp(answer["weighted_ili_pct"], answer["unweighted_ili_pct"], "population weighting", 1e-6),
            "retained_population_total": _fp(answer["retained_population_total"], answer["retained_population_total"] + 1, "ACS denominator"),
            "retained_state_count": _fp(n, 1, "latest state rows"),
            "weighted_minus_unweighted_pp": _fp(answer["weighted_minus_unweighted_pp"], 0.0, "signed gap", 1e-6),
        }
        return answer, fp
    finally:
        c.close()


def mortality(week: str, near: bool = False):
    c = _db()
    try:
        rows = c.execute("""SELECT deaths FROM fact_pi_mortality_weekly_natl
                           WHERE mmwr_year='2023' AND mmwr_week=?
                           ORDER BY demographic_type, demographic_value, pathogen_code""", [week]).fetchall()
        vals = [float(r[0]) for r in rows if r[0] is not None and str(r[0]).strip()]
        blanks = len(rows) - len(vals)
        observed = round(sum(vals), 6)
        minimum = blanks
        maximum = blanks * 9
        if not near:
            answer = {
                "table_row_count": len(rows),
                "suppressed_row_count": blanks,
                "observed_deaths_sum": observed,
                "suppressed_minimum_deaths": minimum,
                "zero_fill_undercount_max": maximum,
                "suppression_interpretation": "blank_cells_represent_1_to_9_deaths",
            }
            fp = {
                "suppressed_row_count": _fp(blanks, 0, "NCHS suppressed rows"),
                "observed_deaths_sum": _fp(observed, round(observed + maximum, 6), "explicit deaths"),
                "suppressed_minimum_deaths": _fp(minimum, 0, "suppression lower bound"),
                "zero_fill_undercount_max": _fp(maximum, 0, "zero-fill loss"),
            }
        else:
            total = len(rows)
            answer = {
                "national_table_rows": total,
                "suppressed_rows": blanks,
                "explicit_deaths": observed,
                "minimum_hidden_deaths": minimum,
                "maximum_zero_fill_loss": maximum,
                "blank_cell_policy": "suppressed_range_one_through_nine",
            }
            fp = {
                "explicit_deaths": _fp(observed, round(observed + maximum, 6), "numeric death cells"),
                "minimum_hidden_deaths": _fp(minimum, 0, "minimum hidden count"),
                "maximum_zero_fill_loss": _fp(maximum, 0, "zero-fill counterfactual"),
            }
        return answer, fp
    finally:
        c.close()


def mountain_queue():
    c = _db()
    try:
        q = """WITH ranked AS (
          SELECT f.state_code, CAST(f.mmwr_week AS INTEGER) AS w,
                 try_cast(f.ili AS DOUBLE) AS ili,
                 row_number() OVER (PARTITION BY f.state_code,f.mmwr_year,f.mmwr_week,f.age_group_code
                   ORDER BY try_cast(f.issue AS INTEGER) DESC, try_cast(f.lag AS INTEGER) ASC, f.issue DESC) rn
          FROM fact_ili_weekly_parquet f
          WHERE f.mmwr_year='2024' AND f.age_group_code='total'
            AND f.state_code <> 'US' AND f.state_code NOT LIKE 'HHS%'
        ), latest AS (SELECT * FROM ranked WHERE rn=1), paired AS (
          SELECT l.*, lag(w) OVER (PARTITION BY state_code ORDER BY w) pw,
                 lag(ili) OVER (PARTITION BY state_code ORDER BY w) pi
          FROM latest l
        )
        SELECT p.state_code,p.w,p.ili,p.pi
        FROM paired p JOIN dim_state s USING(state_code)
        WHERE p.pw=p.w-1 AND s.census_division='Mountain'
        ORDER BY p.state_code,p.w"""
        rows = c.execute(q).fetchall()
        ds = [float(r[2]) - float(r[3]) for r in rows]
        absds = [abs(x) for x in ds]
        max_i = max(range(len(ds)), key=lambda i: absds[i])
        answer = {
            "represented_states": len({r[0] for r in rows}),
            "adjacent_comparisons": len(ds),
            "strict_trend_comparisons": sum(abs(x) > 0.1 for x in ds),
            "strict_stable_comparisons": sum(abs(x) <= 0.1 for x in ds),
            "any_nonzero_comparisons": sum(x != 0 for x in ds),
            "exception_queue_size": sum(x != 0 for x in ds) - sum(abs(x) > 0.1 for x in ds),
            "largest_absolute_change_pp": round(absds[max_i], 6),
            "largest_change_state_code": rows[max_i][0],
            "largest_change_week": int(rows[max_i][1]),
            "mean_absolute_change_pp": round(sum(absds) / len(absds), 6),
            "queue_disposition": "review_small_changes_before_escalation",
        }
        fp = {
            "exception_queue_size": _fp(answer["exception_queue_size"], 0, "strict threshold exceptions"),
            "any_nonzero_comparisons": _fp(answer["any_nonzero_comparisons"], answer["strict_trend_comparisons"], "nonzero contrast"),
            "largest_absolute_change_pp": _fp(answer["largest_absolute_change_pp"], 0.0, "largest movement", 1e-6),
            "strict_stable_comparisons": _fp(answer["strict_stable_comparisons"], 0, "stable threshold pairs"),
        }
        return answer, fp
    finally:
        c.close()


def sentinel_near():
    c = _db()
    try:
        r = c.execute("""SELECT COUNT(*),
          COUNT(*) FILTER (WHERE percent_positive='.'),
          COUNT(try_cast(percent_positive AS DOUBLE)),
          COUNT(*) FILTER (WHERE percent_positive='.' AND total_specimens IS NULL AND positive_count IS NULL),
          SUM(COALESCE(positive_count,0)), SUM(COALESCE(total_specimens,0))
          FROM fact_virology_weekly
          WHERE source_id='cdc_resp_naat_positivity' AND mmwr_year=2026 AND mmwr_week='14'
            AND state_code='STATE_AGG' AND subtype_code='RSV__'""").fetchone()
        n, dots, nums, paired, pos, spec = [int(x or 0) if i < 4 else float(x or 0) for i, x in enumerate(r)]
        pseudo = round(100.0 * pos / spec, 6) if spec else 0.0
        answer = {
            "matching_rows": n,
            "sentinel_rows": dots,
            "numeric_rows": nums,
            "sentinel_rows_with_missing_counts": paired,
            "zero_imputed_pseudo_rate": pseudo,
            "sentinel_policy": "dot_is_unavailable_not_zero",
        }
        fp = {
            "sentinel_rows": _fp(dots, 0, "dot sentinel population"),
            "sentinel_rows_with_missing_counts": _fp(paired, 0, "paired missing counts"),
            "zero_imputed_pseudo_rate": _fp(pseudo, 1.0, "zero-imputation contrast"),
        }
        return answer, fp
    finally:
        c.close()


def rsv_change_control():
    c = _db()
    try:
        docs = c.execute("""SELECT slice_key,url,kind,source_id,sha16
          FROM public_health_communication
          WHERE slice_key IN ('acip_rsv_adults_2023','acip_rsv_adults_updated_2024')
          ORDER BY slice_key""").fetchall()
        paths = {
            "acip_rsv_adults_2023": str(Path(PDF_DIR) / "acip_rsv_adults_2023.pdf"),
            "acip_rsv_adults_updated_2024": str(Path(PDF_DIR) / "acip_rsv_adults_updated_2024.pdf"),
        }
        text = {}
        for key, path in paths.items():
            text[key] = " ".join(subprocess.run(["pdftotext", "-layout", path, "-"], check=True, capture_output=True, text=True).stdout.split())
        baseline_one = bool(re.search(r'[≥>=]\s*60 years may receive a single dose', text["acip_rsv_adults_2023"], re.I))
        all75 = bool(re.search(r'all adults aged\s*[≥>=]\s*75 years', text["acip_rsv_adults_updated_2024"], re.I))
        risk6074 = bool(re.search(r'adults aged 60.?74 years who are at increased risk', text["acip_rsv_adults_updated_2024"], re.I))
        cohort_total = 3
        updated = int(all75) + int(risk6074)
        answer = {
            "registered_document_count": len(docs),
            "baseline_document": docs[0][0],
            "updated_document": docs[1][0],
            "baseline_blanket_recommendation": baseline_one,
            "updated_recommended_cohorts": updated,
            "risk_gated_60_74_cohorts": int(risk6074),
            "updated_dose_total": updated,
            "baseline_dose_total": cohort_total if baseline_one else 0,
            "changed_cohort_count": cohort_total - updated,
            "change_control_conclusion": "updated guidance narrows routine adult recommendation",
        }
        fp = {
            "updated_recommended_cohorts": _fp(updated, cohort_total, "updated age-risk rule"),
            "risk_gated_60_74_cohorts": _fp(int(risk6074), 0, "risk-gated cohort"),
            "updated_dose_total": _fp(updated, cohort_total, "updated dose count"),
            "changed_cohort_count": _fp(cohort_total - updated, 0, "changed cohorts"),
        }
        return answer, fp
    finally:
        c.close()


def rsv_matrix():
    c = _db()
    try:
        doc = c.execute("SELECT slice_key FROM public_health_communication WHERE slice_key='acip_rsv_adults_updated_2024'").fetchone()[0]
        matrix = [
            {"age_band": "60-74_no_increased_risk", "dose_count": 0, "effective_document": doc, "eligibility": "not_recommended_by_age_rule", "naive_60_plus_status": "recommended"},
            {"age_band": "60-74_increased_risk", "dose_count": 1, "effective_document": doc, "eligibility": "recommended_if_increased_risk", "naive_60_plus_status": "recommended"},
            {"age_band": "75_plus", "dose_count": 1, "effective_document": doc, "eligibility": "recommended", "naive_60_plus_status": "recommended"},
        ]
        answer = {"eligibility_matrix": matrix, "effective_document": doc, "naive_rule": "all adults 60+ recommended", "dose_total": sum(x["dose_count"] for x in matrix), "risk_restricted_rows": sum(x["eligibility"] == "recommended_if_increased_risk" for x in matrix)}
        fp = {"dose_total": _fp(answer["dose_total"], len(matrix), "updated dose matrix"), "risk_restricted_rows": _fp(answer["risk_restricted_rows"], 0, "risk condition")}
        return answer, fp
    finally:
        c.close()


def jit_h7():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from g8r_rs_jit_core import compute
    answer, fp, checks = compute("47", 2025, "53")
    return answer, fp, checks

