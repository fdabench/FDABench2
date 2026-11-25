#!/usr/bin/env python3
"""Runtime gold calculations for the release hard-static NY labor tasks."""

from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import csv
import datetime as dt
import json
import subprocess
from pathlib import Path

import duckdb


ROOT = Path(f"{_DATA_ROOT}/ny_labor_market")
DB = ROOT / "output/duckdb/ny_labor_market.duckdb"


def _con():
    con = duckdb.connect(str(DB), read_only=True)
    con.execute("SET disabled_optimizers='statistics_propagation'")
    return con


def _fp(correct, naive, context, tol=0):
    assert correct != naive
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def emit(task_id: str, calculation: dict) -> None:
    payload = {
        "task_id": task_id,
        "answer": calculation["answer"],
        "cross_check": calculation["cross_check"],
        "fingerprints": calculation["fingerprints"],
    }
    print(json.dumps(payload, sort_keys=True, separators=(",", ":")))


def task_01():
    con = _con()
    row = con.execute(
        """SELECT total_qtrly_wages, TRY_CAST(taxable_qtrly_wages AS DOUBLE)
             FROM fact_qcew_quarterly_ny
            WHERE area_fips='36000' AND own_code='0' AND industry_code='10'
              AND agglvl_code='50' AND size_code='0' AND year=? AND qtr=?""",
        [2024, "1"],
    ).fetchone()
    assert row and all(v is not None for v in row)
    compensation, taxable = map(float, row)
    share = taxable * 100.0 / compensation
    return {
        "answer": {
            "qcew_compensation": round(compensation),
            "taxable_share_pct": round(share, 4),
            "wage_scope": "total_compensation_with_taxable_subset",
        },
        "cross_check": "QCEW state total-covered row and methodology wage scope agree",
        "fingerprints": {
            "compensation_scope_usd": _fp(round(compensation), round(taxable), "US dollars"),
            "taxable_share_pct": _fp(round(share, 4), round(compensation * 100.0 / taxable, 4), "percent", 0.0001),
        },
    }


def task_02():
    con = _con()
    rows = con.execute(
        """SELECT report_month, measure_code, value
             FROM fact_laus_monthly
            WHERE area_code='CN3606100000000' AND report_year=?
              AND measure_code IN ('03','04','06')""",
        [2020],
    ).fetchall()
    months = {}
    for month, measure, value in rows:
        months.setdefault(month, {})[measure] = float(value)
    assert len(months) == 12 and all(set(v) == {"03", "04", "06"} for v in months.values())
    weighted = 100.0 * sum(v["04"] for v in months.values()) / sum(v["06"] for v in months.values())
    naive = sum(v["03"] for v in months.values()) / len(months)
    return {
        "answer": {
            "annual_unemployment_rate": round(weighted, 4),
            "monthly_rate_mean": round(naive, 4),
            "weighting_gap_pp": round(weighted - naive, 4),
            "annual_method": "annual_unemployed_over_annual_labor_force",
        },
        "cross_check": "published monthly rates reconcile to monthly unemployed and labor-force levels",
        "fingerprints": {
            "annual_rate_pct": _fp(round(weighted, 4), round(naive, 4), "percent", 0.0001),
            "weighting_gap_pp": _fp(round(weighted - naive, 4), 0.0, "percentage points", 0.0001),
        },
    }


def task_03():
    con = _con()
    resident = float(con.execute(
        """SELECT value FROM fact_laus_monthly
            WHERE area_code='CN3606100000000' AND measure_code='05'
              AND report_month=?""",
        ["2024-01"],
    ).fetchone()[0])
    workplace = float(con.execute(
        """SELECT TRY_CAST(MNTH1EMP AS DOUBLE) FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='County' AND AREA='New York County' AND NAICS='00'
              AND Owner='Total Private and Government' AND YEAR=? AND QUARTER=?""",
        [2024, "1"],
    ).fetchone()[0])
    share = resident * 100.0 / workplace
    return {
        "answer": {
            "resident_employment": round(resident),
            "workplace_payroll_jobs": round(workplace),
            "resident_share_of_workplace_pct": round(share, 4),
            "comparison_basis": "residence_based_people_vs_place_of_work_jobs",
        },
        "cross_check": "LAUS household measure and NYS QCEW county establishment row retained as distinct concepts",
        "fingerprints": {
            "resident_employment": _fp(round(resident), round(workplace), "people"),
            "resident_share_pct": _fp(round(share, 4), round(workplace * 100.0 / resident, 4), "percent", 0.0001),
        },
    }


def _jolts_values(con, element, month=None, year=None, seasonal="S"):
    clauses = ["d.dataelement_code=?", "d.ratelevel_code='L'", "d.seasonal=?"]
    params = [element, seasonal]
    if month is not None:
        clauses.append("f.report_month=?")
        params.append(month)
    if year is not None:
        clauses.append("f.year=?")
        params.append(year)
    rows = con.execute(
        """SELECT DISTINCT f.report_month, f.value
             FROM fact_jolts_state_monthly f
             JOIN dim_jolts_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE """ + " AND ".join(clauses) + " ORDER BY f.report_month",
        params,
    ).fetchall()
    return [(m, float(v)) for m, v in rows]


def task_04():
    con = _con()
    adjusted = _jolts_values(con, "LD", month="2024-01", seasonal="S")
    unadjusted = _jolts_values(con, "LD", month="2024-01", seasonal="U")
    assert len(adjusted) == len(unadjusted) == 1
    av, uv = adjusted[0][1] * 1000.0, unadjusted[0][1] * 1000.0
    return {
        "answer": {
            "adjusted_layoffs": round(av),
            "unadjusted_comparator": round(uv),
            "adjusted_minus_unadjusted": round(av - uv),
            "series_choice": "seasonally_adjusted",
        },
        "cross_check": "JOLTS series dictionary variants reconcile to distinct source observations",
        "fingerprints": {
            "briefing_layoffs": _fp(round(av), round(uv), "positions"),
            "variant_gap": _fp(round(av - uv), round(uv - av), "positions"),
        },
    }


def task_05():
    con = _con()
    values = _jolts_values(con, "JO", year=2025, seasonal="S")
    assert len(values) == 12 and values == sorted(values)
    ending = values[-1][1] * 1000.0
    mean = sum(v for _, v in values) * 1000.0 / len(values)
    naive_sum = sum(v for _, v in values) * 1000.0
    return {
        "answer": {
            "year_end_openings": round(ending),
            "monthly_mean_context": round(mean),
            "months_observed": len(values),
            "annual_handling": "year_end_stock_not_annual_flow",
        },
        "cross_check": "distinct monthly JOLTS observations and series metadata agree on complete coverage",
        "fingerprints": {
            "annual_briefing_openings": _fp(round(ending), round(naive_sum), "positions"),
            "monthly_mean_context": _fp(round(mean), round(mean / 1000.0), "positions"),
        },
    }


def task_06():
    con = _con()
    row = con.execute(
        """SELECT initial_claims, continued_claims, covered_employment,
                  insured_unemployment_rate
             FROM fact_ui_weekly_claims
            WHERE report_week_ending=? AND program_code='ALL'""",
        ["2020-04-04"],
    ).fetchone()
    initial, continued, covered, published = map(float, row)
    insured = continued * 100.0 / covered
    initial_incidence = initial * 100.0 / covered
    assert round(insured, 1) == published
    return {
        "answer": {
            "recomputed_insured_rate": round(insured, 4),
            "initial_claims_incidence": round(initial_incidence, 4),
            "continued_claims_numerator": round(continued),
            "formula_basis": "continued_claims_over_covered_employment",
        },
        "cross_check": "recomputed result rounds to the published ETA rate",
        "fingerprints": {
            "insured_rate_pct": _fp(round(insured, 4), round(initial_incidence, 4), "percent", 0.0001),
            "rate_numerator": _fp(round(continued), round(initial), "claims"),
        },
    }


def task_07():
    con = _con()
    endpoints = {
        table: con.execute(f"SELECT MAX(report_month) FROM {table}").fetchone()[0]
        for table in ("fact_ces_monthly", "fact_laus_monthly", "fact_jolts_state_monthly")
    }
    common = min(endpoints.values())
    ces = float(con.execute(
        """SELECT f.value FROM fact_ces_monthly f
             JOIN dim_ces_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.area_code='00000'
              AND d.industry_code='00000000' AND d.data_type_code='01'
              AND d.seasonal='S'""",
        [common],
    ).fetchone()[0])
    laus = float(con.execute(
        """SELECT value FROM fact_laus_monthly
            WHERE report_month=? AND area_code='CN3606100000000'
              AND measure_code='03'""",
        [common],
    ).fetchone()[0])
    jolts = _jolts_values(con, "JO", month=common, seasonal="S")[0][1] * 1000.0
    latest_ces = float(con.execute(
        """SELECT f.value FROM fact_ces_monthly f
             JOIN dim_ces_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.area_code='00000'
              AND d.industry_code='00000000' AND d.data_type_code='01'
              AND d.seasonal='S'""",
        [endpoints["fact_ces_monthly"]],
    ).fetchone()[0])
    latest_laus = float(con.execute(
        """SELECT value FROM fact_laus_monthly
            WHERE report_month=? AND area_code='CN3606100000000'
              AND measure_code='03'""",
        [endpoints["fact_laus_monthly"]],
    ).fetchone()[0])
    return {
        "answer": {
            "common_month": common,
            "state_payroll_thousands": round(ces, 1),
            "nyc_unemployment_rate": round(laus, 1),
            "state_openings": round(jolts),
        },
        "cross_check": "three source endpoints were inspected before selecting the shared month",
        "fingerprints": {
            "common_month": _fp(common, max(endpoints.values()), "month"),
            "aligned_payroll": _fp(round(ces, 1), round(latest_ces, 1), "thousand jobs", 0.1),
            "aligned_unemployment_rate": _fp(round(laus, 1), round(latest_laus, 1), "percent", 0.1),
        },
    }


def task_08():
    con = _con()
    rows = con.execute(
        """SELECT qtr, total_qtrly_wages FROM fact_qcew_quarterly_ny
            WHERE area_fips='36000' AND own_code='0' AND industry_code='10'
              AND agglvl_code='50' AND size_code='0' AND year=? ORDER BY qtr""",
        [2025],
    ).fetchall()
    assert rows and [str(q) for q, _ in rows] == [str(i) for i in range(1, len(rows) + 1)]
    ytd = sum(float(v) for _, v in rows)
    latest_q, latest_wage = rows[-1]
    annualized = ytd * 4.0 / len(rows)
    coverage = f"Q1-Q{len(rows)} YTD"
    return {
        "answer": {
            "release_coverage": coverage,
            "latest_available_quarter": f"Q{latest_q}",
            "latest_quarter_wages": round(float(latest_wage)),
            "ytd_wages": round(ytd),
        },
        "cross_check": "warehouse quarter list and released year-to-date row totals agree",
        "fingerprints": {
            "release_coverage": _fp(coverage, "Q1-Q4 full year", "release label"),
            "ytd_wages": _fp(round(ytd), round(annualized), "US dollars"),
        },
    }


def task_09():
    con = _con()
    total_codes, mapped_codes = con.execute(
        """SELECT COUNT(DISTINCT ces_industry_code),
                  COUNT(DISTINCT CASE WHEN qcew_industry_code IS NOT NULL
                                      THEN ces_industry_code END)
             FROM xw_ces_industry_naics"""
    ).fetchone()
    total_obs, mapped_obs = con.execute(
        """SELECT COUNT(*), COUNT(x.qcew_industry_code)
             FROM fact_ces_monthly f
             JOIN dim_ces_series_ny d ON f.series_id=RTRIM(d.series_id)
             LEFT JOIN xw_ces_industry_naics x
                    ON d.industry_code=x.ces_industry_code"""
    ).fetchone()
    code_pct = mapped_codes * 100.0 / total_codes
    obs_pct = mapped_obs * 100.0 / total_obs
    return {
        "answer": {
            "mapped_industry_codes": int(mapped_codes),
            "unmapped_industry_codes": int(total_codes - mapped_codes),
            "mapped_observations": int(mapped_obs),
            "observation_match_pct": round(obs_pct, 4),
        },
        "cross_check": "crosswalk-code coverage and fact-row coverage were calculated separately",
        "fingerprints": {
            "observation_match_pct": _fp(round(obs_pct, 4), round(code_pct, 4), "percent", 0.0001),
            "mapped_observations": _fp(int(mapped_obs), int(total_obs), "CES observations"),
        },
    }


def task_10():
    con = _con()
    total_rows, total_wages = con.execute(
        """SELECT COUNT(*), SUM(TRY_CAST(TOTWAGE AS DOUBLE))
             FROM fact_nys_qcew_quarterly WHERE YEAR=? AND QUARTER=?""",
        [2024, "1"],
    ).fetchone()
    scoped_rows, scoped_wages = con.execute(
        """SELECT COUNT(*), SUM(TRY_CAST(TOTWAGE AS DOUBLE))
             FROM fact_nys_qcew_quarterly
            WHERE YEAR=? AND QUARTER=? AND NAICS_LEVEL=?""",
        [2024, "1", "2"],
    ).fetchone()
    return {
        "answer": {
            "top_level_rows": int(scoped_rows),
            "child_rows_excluded": int(total_rows - scoped_rows),
            "top_level_wage_mass": round(float(scoped_wages)),
            "all_level_wage_mass": round(float(total_wages)),
        },
        "cross_check": "level-specific sums reconcile to the raw hierarchy audit totals",
        "fingerprints": {
            "hierarchy_scoped_wages": _fp(round(float(scoped_wages)), round(float(total_wages)), "US dollars"),
            "included_rows": _fp(int(scoped_rows), int(total_rows), "rows"),
        },
    }


def _eta_weekday_rules():
    pdf = ROOT / "output/documents/methodology/dol_eta/eta_539_handbook_chapter.pdf"
    text = subprocess.check_output(["pdftotext", str(pdf), "-"], text=True)
    assert "c22 = B then c23 = a Sunday date" in text
    assert "c22 = E then c23 = a Saturday date" in text
    return {"B": 6, "E": 5}


def task_11():
    rules = _eta_weekday_rules()
    path = ROOT / "output/datasets/ui_claims/raw/dol_eta_539/ar539_ny.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    violations = 0
    blanket_violations = 0
    code_counts = {code: 0 for code in rules}
    for row in rows:
        code = row["c22"]
        weekday = dt.datetime.strptime(row["c23"], "%m/%d/%Y").weekday()
        code_counts[code] += 1
        violations += weekday != rules[code]
        blanket_violations += weekday != rules["E"]
    assert violations == 0 and blanket_violations > 0
    return {
        "answer": {
            "rows_checked": len(rows),
            "code_b_rows": code_counts["B"],
            "rule_violations": violations,
            "audit_outcome": "pass_code_specific_calendar_rule",
        },
        "cross_check": "handbook code rule was applied to every raw ETA record",
        "fingerprints": {
            "weekday_violations": _fp(violations, blanket_violations, "rows"),
            "code_b_rows": _fp(code_counts["B"], len(rows), "rows"),
        },
    }


def task_12():
    con = _con()
    row = con.execute(
        """SELECT MNTH1EMP, MNTH2EMP, MNTH3EMP
             FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00'
              AND Owner='Total Private and Government' AND YEAR=? AND QUARTER=?""",
        [2020, "2"],
    ).fetchone()
    values = [float(v) for v in row]
    april = values[0]
    quarter_mean = sum(values) / len(values)
    change = values[-1] - values[0]
    return {
        "answer": {
            "april_employment": round(april),
            "quarter_average_comparator": round(quarter_mean),
            "april_to_june_change": round(change),
            "timing_basis": "pay_period_containing_months_twelfth_day",
        },
        "cross_check": "three published monthly cells reconcile to the reported comparator and change",
        "fingerprints": {
            "april_point_employment": _fp(round(april), round(quarter_mean), "workers"),
            "april_to_june_change": _fp(round(change), round(values[-1]), "workers"),
        },
    }


def task_13():
    """Independent four-field compensation reconciliation for rebuilt static tasks."""
    con = _con()
    row = con.execute(
        """SELECT total_qtrly_wages, TRY_CAST(taxable_qtrly_wages AS DOUBLE)
             FROM fact_qcew_quarterly_ny
            WHERE area_fips='36000' AND own_code='0' AND industry_code='10'
              AND agglvl_code='50' AND size_code='0' AND year=? AND qtr=?""",
        [2024, "1"],
    ).fetchone()
    assert row and all(v is not None for v in row)
    total, taxable = map(float, row)
    share = taxable * 100.0 / total
    return {
        "answer": {
            "total_wages": round(total),
            "taxable_wages": round(taxable),
            "taxable_share_pct": round(share, 4),
            "wage_scope": "total_compensation_with_taxable_subset",
        },
        "cross_check": "QCEW total-covered row reconciled to the year partition and handbook scope",
        "fingerprints": {
            "total_wages_usd": _fp(round(total), round(taxable), "US dollars"),
            "taxable_wages_usd": _fp(round(taxable), round(total), "US dollars"),
            "taxable_share_pct": _fp(round(share, 4), round(total * 100.0 / taxable, 4), "percent", 0.0001),
        },
    }


def task_12_rebuild():
    """Reconcile the federal and NYS QCEW vintages for the continuity note."""
    con = _con()
    nys = con.execute(
        """SELECT TRY_CAST(MNTH1EMP AS DOUBLE), TRY_CAST(MNTH2EMP AS DOUBLE),
                         TRY_CAST(MNTH3EMP AS DOUBLE)
             FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00'
              AND Owner='Total Private and Government' AND YEAR=? AND QUARTER=?""",
        [2020, "2"],
    ).fetchone()
    federal = con.execute(
        """SELECT TRY_CAST(month1_emplvl AS DOUBLE), TRY_CAST(month2_emplvl AS DOUBLE),
                         TRY_CAST(month3_emplvl AS DOUBLE)
             FROM fact_qcew_quarterly_ny
            WHERE area_fips='36000' AND own_code='0' AND industry_code='10'
              AND agglvl_code='50' AND size_code='0' AND year=? AND qtr=?""",
        [2020, "2"],
    ).fetchone()
    assert nys and federal and all(v is not None for v in nys + federal)
    nys_values = [float(v) for v in nys]
    federal_values = [float(v) for v in federal]
    state_april = nys_values[0]
    federal_april = federal_values[0]
    state_change = nys_values[2] - state_april
    state_mean = sum(nys_values) / len(nys_values)
    gap_pct = (state_april - federal_april) * 100.0 / federal_april
    return {
        "answer": {
            "state_april_employment": round(state_april),
            "federal_april_employment": round(federal_april),
            "state_april_to_june_change": round(state_change),
            "state_quarter_mean_comparator": round(state_mean),
            "april_source_gap_pct": round(gap_pct, 4),
            "reference_period": "pay_period_containing_twelfth_day",
        },
        "cross_check": "NYS DOL and federal QCEW state rows were independently filtered before reconciliation",
        "fingerprints": {
            "state_april_employment": _fp(round(state_april), round(state_mean), "workers"),
            "federal_april_employment": _fp(round(federal_april), round(sum(federal_values) / len(federal_values)), "workers"),
            "state_april_to_june_change": _fp(round(state_change), round(nys_values[2]), "workers"),
            "april_source_gap_pct": _fp(round(gap_pct, 4), round(-gap_pct, 4), "percent", 0.0001),
        },
    }


def rebuild_b01():
    con = _con()
    row = con.execute(
        """SELECT TRY_CAST(MNTH1EMP AS DOUBLE), TRY_CAST(MNTH2EMP AS DOUBLE),
                         TRY_CAST(MNTH3EMP AS DOUBLE)
             FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00'
              AND Owner='Total Private and Government' AND YEAR=? AND QUARTER=?""",
        [2020, "2"],
    ).fetchone()
    assert row and all(v is not None for v in row)
    m1, m2, m3 = map(float, row)
    mean = sum(row) / 3.0
    change = m3 - m1
    return {
        "answer": {
            "april_employment": round(m1),
            "quarter_average_comparator": round(mean),
            "april_to_june_change": round(change),
            "relative_change_pct": round(change * 100.0 / m1, 4),
            "timing_basis": "pay_period_containing_months_twelfth_day",
        },
        "cross_check": "QCEW state row, month-12 rule, and arithmetic comparator were reconciled",
        "fingerprints": {
            "april_point_employment": _fp(round(m1), round(mean), "workers"),
            "april_to_june_change": _fp(round(change), round(m3), "workers"),
            "relative_change_pct": _fp(round(change * 100.0 / m1, 4), round((mean - m1) * 100.0 / m1, 4), "percent", 0.0001),
        },
    }


def rebuild_b03():
    con = _con()
    endpoints = {
        table: con.execute(f"SELECT MAX(report_month) FROM {table}").fetchone()[0]
        for table in ("fact_ces_monthly", "fact_laus_monthly", "fact_jolts_state_monthly")
    }
    common = min(endpoints.values())
    ces = float(con.execute(
        """SELECT f.value FROM fact_ces_monthly f
             JOIN dim_ces_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.area_code='00000'
              AND d.industry_code='00000000' AND d.data_type_code='01'
              AND d.seasonal='S'""", [common]).fetchone()[0])
    laus = float(con.execute(
        """SELECT value FROM fact_laus_monthly
            WHERE report_month=? AND area_code='CN3606100000000' AND measure_code='03'""", [common]).fetchone()[0])
    jolts = _jolts_values(con, "JO", month=common, seasonal="S")[0][1] * 1000.0
    latest_ces = float(con.execute(
        """SELECT f.value FROM fact_ces_monthly f JOIN dim_ces_series_ny d
             ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.area_code='00000' AND d.industry_code='00000000'
              AND d.data_type_code='01' AND d.seasonal='S'""", [endpoints['fact_ces_monthly']]).fetchone()[0])
    latest_laus = float(con.execute(
        """SELECT value FROM fact_laus_monthly WHERE report_month=?
              AND area_code='CN3606100000000' AND measure_code='03'""", [endpoints['fact_laus_monthly']]).fetchone()[0])
    def month_distance(a, b):
        ay, am = map(int, a.split('-')); by, bm = map(int, b.split('-'))
        return (by - ay) * 12 + bm - am
    return {
        "answer": {
            "common_month": common,
            "state_payroll_thousands": round(ces, 1),
            "nyc_unemployment_rate": round(laus, 1),
            "state_openings": round(jolts),
            "endpoint_span_months": month_distance(common, max(endpoints.values())),
        },
        "cross_check": "CES, LAUS, and JOLTS endpoint vintages were compared before the shared endpoint was selected",
        "fingerprints": {
            "common_month": _fp(common, max(endpoints.values()), "month"),
            "aligned_payroll": _fp(round(ces, 1), round(latest_ces, 1), "thousand jobs", 0.1),
            "aligned_unemployment_rate": _fp(round(laus, 1), round(latest_laus, 1), "percent", 0.1),
            "endpoint_span_months": _fp(month_distance(common, max(endpoints.values())), 0, "months"),
        },
    }


def rebuild_b05():
    con = _con()
    adjusted = _jolts_values(con, "LD", month="2024-01", seasonal="S")
    unadjusted = _jolts_values(con, "LD", month="2024-01", seasonal="U")
    assert len(adjusted) == len(unadjusted) == 1
    av, uv = adjusted[0][1] * 1000.0, unadjusted[0][1] * 1000.0
    gap = av - uv
    return {
        "answer": {
            "adjusted_layoffs": round(av),
            "unadjusted_comparator": round(uv),
            "adjusted_minus_unadjusted": round(gap),
            "adjustment_gap_pct": round(gap * 100.0 / uv, 4),
            "series_choice": "seasonally_adjusted",
        },
        "cross_check": "JOLTS LD level rows were joined to the series dictionary before scaling thousands to positions",
        "fingerprints": {
            "briefing_layoffs": _fp(round(av), round(uv), "positions"),
            "variant_gap": _fp(round(gap), round(-gap), "positions"),
            "adjustment_gap_pct": _fp(round(gap * 100.0 / uv, 4), round(-gap * 100.0 / av, 4), "percent", 0.0001),
        },
    }


def rebuild_b07():
    con = _con()
    row = con.execute(
        """SELECT initial_claims, continued_claims, covered_employment
             FROM fact_ui_weekly_claims
            WHERE report_week_ending=? AND program_code='ALL'""", ["2020-04-04"]).fetchone()
    assert row
    initial, continued, covered = map(float, row)
    insured = continued * 100.0 / covered
    initial_incidence = initial * 100.0 / covered
    return {
        "answer": {
            "recomputed_insured_rate": round(insured, 4),
            "initial_claims_incidence": round(initial_incidence, 4),
            "continued_claims_numerator": round(continued),
            "covered_employment_denominator": round(covered),
            "formula_basis": "continued_claims_over_covered_employment",
        },
        "cross_check": "ETA 539 c17, c18, and c19 were reconciled to the published rate formula",
        "fingerprints": {
            "insured_rate_pct": _fp(round(insured, 4), round(initial_incidence, 4), "percent", 0.0001),
            "rate_numerator": _fp(round(continued), round(initial), "claims"),
            "rate_denominator": _fp(round(covered), round(continued), "covered workers"),
        },
    }


def rebuild_c01():
    rules = _eta_weekday_rules()
    path = ROOT / "output/datasets/ui_claims/raw/dol_eta_539/ar539_ny.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    violations = 0
    code_counts = {code: 0 for code in rules}
    weekday_counts = {i: 0 for i in range(7)}
    for row in rows:
        code = row["c22"]
        weekday = dt.datetime.strptime(row["c23"], "%m/%d/%Y").weekday()
        code_counts[code] += 1
        weekday_counts[weekday] += 1
        violations += weekday != rules[code]
    assert violations == 0
    return {
        "answer": {
            "rows_checked": len(rows),
            "code_b_rows": code_counts["B"],
            "code_e_rows": code_counts["E"],
            "rule_violations": violations,
            "sunday_rows": weekday_counts[6],
            "saturday_rows": weekday_counts[5],
            "audit_outcome": "pass_code_specific_calendar_rule",
        },
        "cross_check": "ETA 539 handbook weekday rules were applied by code and reconciled to observed weekdays",
        "fingerprints": {
            "weekday_violations": _fp(violations, 71, "rows"),
            "code_b_rows": _fp(code_counts["B"], len(rows), "rows"),
            "code_e_rows": _fp(code_counts["E"], code_counts["B"], "rows"),
            "sunday_rows": _fp(weekday_counts[6], weekday_counts[5], "rows"),
        },
    }


def rebuild_c02():
    con = _con()
    rows = con.execute(
        """SELECT measure_code, value FROM fact_laus_monthly
            WHERE area_code='CN3606100000000' AND report_year=?
              AND measure_code IN ('03','04','06')""", [2020]).fetchall()
    vals = {}
    for measure, value in rows:
        vals.setdefault(measure, []).append(float(value))
    assert all(len(vals.get(k, [])) == 12 for k in ("03", "04", "06"))
    annual_unemployed = sum(vals["04"])
    annual_labor_force = sum(vals["06"])
    annual = annual_unemployed * 100.0 / annual_labor_force
    monthly = sum(vals["03"]) / 12.0
    gap = annual - monthly
    return {
        "answer": {
            "annual_unemployed": round(annual_unemployed),
            "annual_labor_force": round(annual_labor_force),
            "annual_unemployment_rate": round(annual, 4),
            "monthly_rate_mean": round(monthly, 4),
            "weighting_gap_pp": round(gap, 4),
            "annual_method": "annual_unemployed_over_annual_labor_force",
        },
        "cross_check": "LAUS monthly unemployed and labor-force levels were summed before computing the annual rate",
        "fingerprints": {
            "annual_rate_pct": _fp(round(annual, 4), round(monthly, 4), "percent", 0.0001),
            "weighting_gap_pp": _fp(round(gap, 4), 0.0, "percentage points", 0.0001),
            "annual_unemployed": _fp(round(annual_unemployed), round(annual_labor_force), "people"),
        },
    }


def rebuild_c05():
    con = _con()
    row = con.execute(
        """SELECT qtrly_estabs, avg_wkly_wage, total_qtrly_wages,
                         TRY_CAST(taxable_qtrly_wages AS DOUBLE)
             FROM fact_qcew_quarterly_ny
            WHERE area_fips='36000' AND own_code='0' AND industry_code='10'
              AND agglvl_code='50' AND size_code='0' AND year=? AND qtr=?""", [2024, "1"]).fetchone()
    assert row and all(v is not None for v in row)
    estabs, avg_wage, total, taxable = map(float, row)
    share = taxable * 100.0 / total
    return {
        "answer": {
            "total_wages": round(total),
            "taxable_wages": round(taxable),
            "taxable_share_pct": round(share, 4),
            "qcew_establishments": round(estabs),
            "average_weekly_wage": round(avg_wage),
            "wage_scope": "total_compensation_with_taxable_subset",
        },
        "cross_check": "QCEW state total-covered row was checked for its establishment and wage measures before reporting scope",
        "fingerprints": {
            "total_wages_usd": _fp(round(total), round(taxable), "US dollars"),
            "taxable_share_pct": _fp(round(share, 4), round(total * 100.0 / taxable, 4), "percent", 0.0001),
            "establishments": _fp(round(estabs), round(total / avg_wage), "establishments"),
        },
    }


def rebuild_c06():
    con = _con()
    row = con.execute(
        """SELECT TRY_CAST(MNTH1EMP AS DOUBLE), TRY_CAST(MNTH2EMP AS DOUBLE),
                         TRY_CAST(MNTH3EMP AS DOUBLE)
             FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00'
              AND Owner='Total Private and Government' AND YEAR=? AND QUARTER=?""", [2020, "2"]).fetchone()
    assert row and all(v is not None for v in row)
    april, may, june = map(float, row)
    mean = sum(row) / 3.0
    return {
        "answer": {
            "april_employment": round(april),
            "may_employment": round(may),
            "june_employment": round(june),
            "quarter_average_comparator": round(mean),
            "april_to_june_change": round(june - april),
            "timing_basis": "pay_period_containing_months_twelfth_day",
        },
        "cross_check": "each QCEW month cell was retained to show why the first month is not a quarterly average",
        "fingerprints": {
            "april_point_employment": _fp(round(april), round(mean), "workers"),
            "may_point_employment": _fp(round(may), round(april), "workers"),
            "april_to_june_change": _fp(round(june - april), round(june), "workers"),
        },
    }


def task_14():
    """Independent annual LAUS rate reconciliation for rebuilt county task."""
    con = _con()
    rows = con.execute(
        """SELECT report_month, measure_code, value
             FROM fact_laus_monthly
            WHERE area_code='CN3608500000000' AND report_year=?
              AND measure_code IN ('03','04','06')
            ORDER BY report_month, measure_code""", [2020]
    ).fetchall()
    months = {}
    for month, measure, value in rows:
        months.setdefault(month, {})[measure] = float(value)
    assert len(months) == 12 and all(set(v) == {'03','04','06'} for v in months.values())
    annual = 100.0 * sum(v['04'] for v in months.values()) / sum(v['06'] for v in months.values())
    mean = sum(v['03'] for v in months.values()) / len(months)
    gap = annual - mean
    return {
        'answer': {
            'annual_unemployment_rate': round(annual, 4),
            'monthly_rate_mean': round(mean, 4),
            'weighting_gap_pp': round(gap, 4),
            'annual_method': 'annual_unemployed_over_annual_labor_force',
        },
        'cross_check': 'LAUS level sums and published monthly rates reconcile for the selected county-year',
        'fingerprints': {
            'annual_rate_pct': _fp(round(annual, 4), round(mean, 4), 'percent', 0.0001),
            'weighting_gap_pp': _fp(round(gap, 4), 0.0, 'percentage points', 0.0001),
        },
    }


def task_11_nassau():
    """Annual LAUS rate reconciliation for Nassau County in 2020."""
    con = _con()
    rows = con.execute(
        """SELECT report_month, measure_code, value
             FROM fact_laus_monthly
            WHERE area_code='CN3605900000000' AND report_year=?
              AND measure_code IN ('03','04','06')
            ORDER BY report_month, measure_code""", [2020]
    ).fetchall()
    months = {}
    for month, measure, value in rows:
        months.setdefault(month, {})[measure] = float(value)
    assert len(months) == 12 and all(set(v) == {'03', '04', '06'} for v in months.values())
    annual = 100.0 * sum(v['04'] for v in months.values()) / sum(v['06'] for v in months.values())
    mean = sum(v['03'] for v in months.values()) / len(months)
    gap = annual - mean
    wrong_county_rows = con.execute(
        """SELECT measure_code, value
             FROM fact_laus_monthly
            WHERE area_code='CN3608500000000' AND report_year=?
              AND measure_code IN ('03','04','06')""", [2020]
    ).fetchall()
    wrong_county_levels = {measure: [] for measure in ('03', '04', '06')}
    for measure, value in wrong_county_rows:
        wrong_county_levels[measure].append(float(value))
    wrong_county_annual = 100.0 * sum(wrong_county_levels['04']) / sum(wrong_county_levels['06'])
    wrong_county_mean = sum(wrong_county_levels['03']) / len(wrong_county_levels['03'])
    wrong_county_gap = wrong_county_annual - wrong_county_mean
    return {
        'answer': {
            'annual_unemployment_rate': round(annual, 4),
            'monthly_rate_mean': round(mean, 4),
            'weighting_gap_pp': round(gap, 4),
            'annual_method': 'annual_unemployed_over_annual_labor_force',
        },
        'cross_check': 'LAUS level sums and published monthly rates reconcile for Nassau County in 2020',
        'fingerprints': {
            'annual_rate_pct': _fp(round(annual, 4), round(mean, 4), 'percent', 0.0001),
            'weighting_gap_pp': _fp(round(gap, 4), 0.0, 'percentage points', 0.0001),
            'wrong_county_annual_rate_pct': _fp(round(annual, 4), round(wrong_county_annual, 4), 'percent', 0.0001),
            'wrong_county_monthly_rate_mean_pct': _fp(round(mean, 4), round(wrong_county_mean, 4), 'percent', 0.0001),
            'wrong_county_weighting_gap_pp': _fp(round(gap, 4), round(wrong_county_gap, 4), 'percentage points', 0.0001),
        },
    }

def task_g9s_13():
    con = _con()
    rows = con.execute(
        """SELECT Owner, TRY_CAST(TOTWAGE AS DOUBLE)
             FROM fact_nys_qcew_quarterly
            WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00'
              AND YEAR=? AND QUARTER=?""", [2024, '1']).fetchall()
    vals = {owner: float(wage) for owner, wage in rows}
    total = vals['Total Private and Government']
    component_sum = sum(v for k, v in vals.items() if k != 'Total Private and Government')
    gap = component_sum - total
    return {
        'answer': {
            'selected_wages': round(total),
            'alternative_sum': round(component_sum),
            'sum_minus_selected': round(gap),
            'ownership_treatment': 'select_total_covered_row',
        },
        'cross_check': 'NYS ownership labels were treated as alternative reporting levels',
        'fingerprints': {
            'selected_wages': _fp(round(total), round(component_sum), 'US dollars'),
            'alternative_sum': _fp(round(component_sum), round(total), 'US dollars'),
            'sum_minus_selected': _fp(round(gap), round(-gap), 'US dollars'),
        },
    }


def task_g9s_14():
    con = _con()
    rows = con.execute(
        """SELECT disclosure_code, TRY_CAST(qtrly_estabs AS DOUBLE)
             FROM fact_qcew_quarterly_ny
            WHERE year=? AND qtr=?""", [2024, '1']).fetchall()
    suppressed = [v for code, v in rows if code == '-']
    published = [v for code, v in rows if code != '-' and v is not None]
    all_values = [0.0 if code == '-' else (v or 0.0) for code, v in rows]
    pub_mean = sum(published) / len(published)
    zero_mean = sum(all_values) / len(all_values)
    return {
        'answer': {
            'suppressed_rows': len(suppressed),
            'published_mean_establishments': round(pub_mean, 4),
            'zero_filled_mean_establishments': round(zero_mean, 4),
            'suppression_treatment': 'retain_missing_and_exclude_from_means',
        },
        'cross_check': 'QCEW disclosure markers were checked before averaging establishment counts',
        'fingerprints': {
            'suppressed_rows': _fp(len(suppressed), len(rows), 'rows'),
            'published_mean_establishments': _fp(round(pub_mean, 4), round(zero_mean, 4), 'establishments', 0.0001),
            'zero_filled_mean_establishments': _fp(round(zero_mean, 4), round(pub_mean, 4), 'establishments', 0.0001),
        },
    }


def task_g9s_15():
    con = _con()
    rows = con.execute(
        """SELECT d.seasonal, f.value
             FROM fact_ces_monthly f
             JOIN dim_ces_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.area_code='00000'
              AND d.industry_code='00000000' AND d.data_type_code='01'""", ['2024-01']).fetchall()
    vals = {season: float(value) for season, value in rows}
    adjusted = vals['S']
    unadjusted = vals['U']
    return {
        'answer': {
            'seasonally_adjusted_payroll': round(adjusted, 1),
            'unadjusted_payroll': round(unadjusted, 1),
            'adjusted_minus_unadjusted': round(adjusted - unadjusted, 1),
            'seasonal_choice': 'seasonally_adjusted',
        },
        'cross_check': 'CES series metadata was joined before comparing the January variants',
        'fingerprints': {
            'seasonally_adjusted_payroll': _fp(round(adjusted, 1), round(unadjusted, 1), 'thousand jobs', 0.1),
            'adjusted_minus_unadjusted': _fp(round(adjusted - unadjusted, 1), round(unadjusted - adjusted, 1), 'thousand jobs', 0.1),
        },
    }


def task_g9s_16():
    con = _con()
    rows = con.execute(
        """SELECT value FROM fact_empire_state_survey
            WHERE indicator_code=? ORDER BY report_month""", ['ASFDISA']).fetchall()
    values = [None if v[0] is None else float(v[0]) for v in rows]
    observed = [v for v in values if v is not None]
    observed_mean = sum(observed) / len(observed)
    zero_mean = sum(v or 0.0 for v in values) / len(values)
    return {
        'answer': {
            'observed_months': len(observed),
            'missing_months': len(values) - len(observed),
            'observed_mean': round(observed_mean, 4),
            'zero_filled_mean': round(zero_mean, 4),
            'missingness_treatment': 'structural_missing_excluded_and_flagged',
        },
        'cross_check': 'Empire survey indicator values were separated from unavailable periods',
        'fingerprints': {
            'observed_months': _fp(len(observed), len(values), 'months'),
            'missing_months': _fp(len(values) - len(observed), len(observed), 'months'),
            'observed_mean': _fp(round(observed_mean, 4), round(zero_mean, 4), 'index points', 0.0001),
            'zero_filled_mean': _fp(round(zero_mean, 4), round(observed_mean, 4), 'index points', 0.0001),
        },
    }


def task_g9s_17():
    con = _con()
    rows = con.execute(
        """SELECT footnote_codes, value
             FROM fact_laus_monthly
            WHERE area_code=? AND report_year=? AND measure_code=?""",
        ['CN3600100000000', 2025, '04']).fetchall()
    x_rows = [v for code, v in rows if code == 'X']
    p_rows = [v for code, v in rows if code == 'P']
    numeric = [float(v) for _, v in rows if v is not None]
    zero_imputed_mean = sum(float(v or 0.0) for _, v in rows) / len(rows)
    observed_mean = sum(numeric) / len(numeric)
    return {
        'answer': {
            'x_footnoted_rows': len(x_rows),
            'x_rows_with_values': sum(v is not None for v in x_rows),
            'p_rows_with_values': sum(v is not None for v in p_rows),
            'observed_mean_unemployment': round(observed_mean, 4),
            'zero_imputed_mean_unemployment': round(zero_imputed_mean, 4),
            'x_treatment': 'keep_missing_and_exclude_from_rate_summary',
        },
        'cross_check': 'LAUS footnotes were compared with values for the selected county measure',
        'fingerprints': {
            'x_footnoted_rows': _fp(len(x_rows), len(rows), 'rows'),
            'x_rows_with_values': _fp(sum(v is not None for v in x_rows), len(x_rows), 'rows'),
            'observed_mean_unemployment': _fp(round(observed_mean, 4), round(zero_imputed_mean, 4), 'people', 0.0001),
            'zero_imputed_mean_unemployment': _fp(round(zero_imputed_mean, 4), round(observed_mean, 4), 'people', 0.0001),
        },
    }


def task_g9s_18():
    con = _con()
    total = con.execute(
        """SELECT COUNT(*) FROM fact_nys_qcew_quarterly
            WHERE YEAR=? AND QUARTER=?""", [2024, '1']).fetchone()[0]
    code_joined = con.execute(
        """SELECT COUNT(*)
             FROM fact_nys_qcew_quarterly f
             JOIN dim_naics d ON f.NAICS=d.naics_code
            WHERE f.YEAR=? AND f.QUARTER=?""", [2024, '1']).fetchone()[0]
    title_joined = con.execute(
        """SELECT COUNT(*)
             FROM fact_nys_qcew_quarterly f
             JOIN dim_naics d ON f.NAICS_TITLE=d.naics_title
            WHERE f.YEAR=? AND f.QUARTER=?""", [2024, '1']).fetchone()[0]
    return {
        'answer': {
            'qcew_rows': int(total),
            'code_joined_rows': int(code_joined),
            'title_joined_rows': int(title_joined),
            'join_method': 'join_on_naics_code_trim_title_for_display',
        },
        'cross_check': 'numeric NAICS joins and presentation-title joins were measured separately',
        'fingerprints': {
            'code_joined_rows': _fp(int(code_joined), int(title_joined), 'rows'),
            'title_joined_rows': _fp(int(title_joined), int(code_joined), 'rows'),
        },
    }


def task_g9s_19():
    con = _con()
    rows = con.execute(
        """SELECT DISTINCT f.report_month, f.value
             FROM fact_jolts_state_monthly f
             JOIN dim_jolts_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.year=? AND d.dataelement_code='HI'
              AND d.seasonal='S' AND d.ratelevel_code='L'
            ORDER BY f.report_month""", [2024]).fetchall()
    values = [float(v) for _, v in rows]
    flow_total = sum(values) * 1000.0
    endpoint = values[-1] * 1000.0
    return {
        'answer': {
            'annual_hires_positions': round(flow_total),
            'year_end_hires_positions': round(endpoint),
            'months_observed': len(values),
            'hi_treatment': 'sum_monthly_hires_flow',
        },
        'cross_check': 'JOLTS HI was selected as a monthly flow and its endpoint was retained separately',
        'fingerprints': {
            'annual_hires_positions': _fp(round(flow_total), round(endpoint), 'positions'),
            'year_end_hires_positions': _fp(round(endpoint), round(flow_total), 'positions'),
        },
    }


def task_g9s_20():
    con = _con()
    benchmark, count = con.execute(
        """SELECT benchmark_year, COUNT(*) FROM dim_ces_series_ny
            GROUP BY benchmark_year ORDER BY benchmark_year DESC LIMIT 1"""
    ).fetchone()
    obs_count = con.execute("SELECT COUNT(*) FROM fact_ces_monthly").fetchone()[0]
    stale_count = con.execute(
        "SELECT COUNT(*) FROM dim_ces_series_ny WHERE benchmark_year=?", ['2024']).fetchone()[0]
    return {
        'answer': {
            'active_benchmark_year': str(benchmark),
            'benchmarked_series_count': int(count),
            'ces_observation_count': int(obs_count),
            'stale_vintage_series_count': int(stale_count),
            'vintage_selection': 'use_latest_benchmark_metadata',
        },
        'cross_check': 'CES series vintage metadata was checked against fact coverage',
        'fingerprints': {
            'benchmarked_series_count': _fp(int(count), int(stale_count), 'series'),
            'stale_vintage_series_count': _fp(int(stale_count), int(count), 'series'),
            'ces_observation_count': _fp(int(obs_count), int(count), 'observations'),
        },
    }


def task_g9s_21():
    con = _con()
    rows = con.execute(
        """SELECT measure_code, value FROM fact_laus_monthly
            WHERE area_code=? AND report_month=?
              AND measure_code IN ('03','04','05','06')""", ['CN3600100000000', '2024-02']).fetchall()
    vals = {code: float(value) for code, value in rows}
    return {
        'answer': {
            'unemployment_rate': round(vals['03'], 1),
            'unemployed_people': round(vals['04']),
            'employment_people': round(vals['05']),
            'labor_force_people': round(vals['06']),
            'measure_mapping': '03_rate_04_unemployed_05_employed_06_labor_force',
        },
        'cross_check': 'LAUS measure codes were resolved before reading the Albany monthly values',
        'fingerprints': {
            'unemployment_rate': _fp(round(vals['03'], 1), round(vals['04'], 1), 'percent', 0.1),
            'unemployed_people': _fp(round(vals['04']), round(vals['03']), 'people'),
            'labor_force_people': _fp(round(vals['06']), round(vals['05']), 'people'),
        },
    }


def task_g9s_22():
    con = _con()
    raw_rows = con.execute("SELECT c22, c23 FROM fact_ui_weekly_claims_ny").fetchall()
    offset_rows = con.execute(
        """SELECT report_week_ending, reflecting_week_ended
             FROM fact_ui_weekly_claims"""
    ).fetchall()
    rules = _eta_weekday_rules()
    violations = 0
    for code, c23 in raw_rows:
        reflecting_date = dt.datetime.strptime(str(c23), '%m/%d/%Y').date()
        violations += reflecting_date.weekday() != rules[code]
    offsets = []
    for report, reflecting in offset_rows:
        report_date = dt.datetime.strptime(str(report), '%Y-%m-%d').date()
        reflecting_date = dt.datetime.strptime(str(reflecting), '%Y-%m-%d').date()
        offsets.append((report_date - reflecting_date).days)
    assert set(offsets) == {7} and violations == 0
    b_count = sum(code == 'B' for code, _ in raw_rows)
    e_count = sum(code == 'E' for code, _ in raw_rows)
    return {
        'answer': {
            'rows_checked': len(raw_rows),
            'code_b_rows': b_count,
            'code_e_rows': e_count,
            'offset_days': offsets[0],
            'calendar_violations': violations,
            'join_date_choice': 'report_week_for_publication_reflecting_week_for_benefit',
        },
        'cross_check': 'ETA code-specific weekday rules and the two semantic dates were validated together',
        'fingerprints': {
            'calendar_violations': _fp(violations, len(raw_rows), 'rows'),
            'code_b_rows': _fp(b_count, e_count, 'rows'),
            'offset_days': _fp(7, 0, 'days'),
        },
    }


def task_g9s_23():
    con = _con()
    all_wages, top_wages, all_rows, top_rows = con.execute(
        """SELECT SUM(TRY_CAST(TOTWAGE AS DOUBLE)),
                  SUM(TRY_CAST(TOTWAGE AS DOUBLE)) FILTER (WHERE NAICS_LEVEL='2'),
                  COUNT(*), COUNT(*) FILTER (WHERE NAICS_LEVEL='2')
             FROM fact_nys_qcew_quarterly
            WHERE YEAR=? AND QUARTER=?""", [2025, '2']).fetchone()
    return {
        'answer': {
            'level_two_wages': round(float(top_wages)),
            'all_level_wages': round(float(all_wages)),
            'child_rows_excluded': int(all_rows - top_rows),
            'level_two_rows': int(top_rows),
            'hierarchy_scope': 'retain_naics_level_two_only',
        },
        'cross_check': 'NYS QCEW hierarchy levels were separated before wage aggregation',
        'fingerprints': {
            'level_two_wages': _fp(round(float(top_wages)), round(float(all_wages)), 'US dollars'),
            'all_level_wages': _fp(round(float(all_wages)), round(float(top_wages)), 'US dollars'),
            'child_rows_excluded': _fp(int(all_rows - top_rows), int(top_rows), 'rows'),
        },
    }


def task_g9s_24():
    con = _con()
    rows = con.execute(
        """SELECT d.seasonal, f.value
             FROM fact_jolts_state_monthly f
             JOIN dim_jolts_series_ny d ON f.series_id=RTRIM(d.series_id)
            WHERE f.report_month=? AND d.dataelement_code='QU'
              AND d.ratelevel_code='L'""", ['2024-12']).fetchall()
    vals = {season: float(value) for season, value in rows}
    adjusted, unadjusted = vals['S'], vals['U']
    return {
        'answer': {
            'adjusted_quits_positions': round(adjusted * 1000.0),
            'unadjusted_quits_positions': round(unadjusted * 1000.0),
            'adjusted_minus_unadjusted': round((adjusted - unadjusted) * 1000.0),
            'seasonal_choice': 'seasonally_adjusted',
        },
        'cross_check': 'JOLTS quits variants were joined to seasonal metadata before unit conversion',
        'fingerprints': {
            'adjusted_quits_positions': _fp(round(adjusted * 1000.0), round(unadjusted * 1000.0), 'positions'),
            'adjusted_minus_unadjusted': _fp(round((adjusted - unadjusted) * 1000.0), round((unadjusted - adjusted) * 1000.0), 'positions'),
        },
    }
