"""Data-derived reference calculations for the NY labor K-dependent targets."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
from pathlib import Path

import duckdb


def connect():
    con = duckdb.connect(str(Path(_DATA_ROOT) / 'ny_labor_market/output/duckdb/ny_labor_market.duckdb'), read_only=True)
    con.execute("SET disabled_optimizers='statistics_propagation'")
    return con


def package(answer, naive, units):
    answer = {k: round(v, 3) if isinstance(v, float) else v for k, v in answer.items()}
    naive = {k: round(v, 3) if isinstance(v, float) else v for k, v in naive.items()}
    fp = {k: {'correct': v, 'naive': naive[k], 'tol': 0.001,
              'context': units[k]} for k, v in answer.items() if v != naive[k]}
    assert fp and all(abs(f['correct'] - f['naive']) > 3 * f['tol'] for f in fp.values())
    return {'answer': answer, 'fingerprints': fp}


def geography_target(variant):
    year, quarter, industry = (2023, '2', '62') if variant == 1 else (2022, '4', '72')
    with connect() as con:
        rows = con.execute('''SELECT AREATYPE, CAST(ESTAB AS BIGINT),
            CAST(MNTH1EMP AS BIGINT), CAST(MNTH2EMP AS BIGINT),
            CAST(MNTH3EMP AS BIGINT), CAST(TOTWAGE AS BIGINT)
            FROM fact_nys_qcew_quarterly
            WHERE AREA='New York City' AND YEAR=? AND QUARTER=?
              AND NAICS=? AND Owner='Private' ORDER BY AREATYPE''',
            [year, quarter, industry]).fetchall()
    chosen = [r for r in rows if r[0] == 'Labor Market Area']
    assert len(chosen) == 1 and len(rows) > len(chosen)

    def calculate(records):
        sites = sum(r[1] for r in records)
        if variant == 1:
            jobs = sum(sum(r[2:5]) for r in records) / 3
            seats = math.ceil(jobs * 0.02)
            return dict(average_jobs=jobs, employer_sites=sites,
                        training_seats=seats, training_budget=seats * 150)
        levy = sum(r[5] for r in records) * 0.002
        return dict(employer_sites=sites, levy_revenue=levy,
                    revenue_per_site=levy / sites, funding_shortfall=10000000 - levy)

    units = (dict(average_jobs='jobs', employer_sites='establishments',
                  training_seats='seats', training_budget='dollars') if variant == 1 else
             dict(employer_sites='establishments', levy_revenue='dollars',
                  revenue_per_site='dollars per establishment', funding_shortfall='dollars'))
    return package(calculate(chosen), calculate(rows), units)


def ownership_target(variant):
    area, year, quarter = ('36029', 2023, '3') if variant == 1 else ('36055', 2022, '4')
    with connect() as con:
        rows = con.execute('''SELECT own_code, CAST(qtrly_estabs AS BIGINT),
            CAST(month1_emplvl AS BIGINT), CAST(month2_emplvl AS BIGINT),
            CAST(month3_emplvl AS BIGINT) FROM fact_qcew_quarterly_ny
            WHERE area_fips=? AND year=? AND qtr=? AND industry_code='10'
              AND size_code='0' ORDER BY own_code''', [area, year, quarter]).fetchall()
    chosen = [r for r in rows if r[0] == '0']
    assert len(chosen) == 1 and len(rows) > len(chosen)

    def calculate(records):
        sites = sum(r[1] for r in records)
        jobs = sum(sum(r[2:5]) for r in records) / 3
        if variant == 1:
            return dict(employer_sites=sites, average_jobs=jobs,
                        mailing_budget=sites * 45, campaign_coverage_pct=1000000 / sites)
        return dict(average_jobs=jobs, within_quarter_job_change=sum(r[4] - r[2] for r in records),
                    mailing_budget=sites * 12, counselor_positions=math.ceil(jobs / 2500))

    units = (dict(employer_sites='establishments', average_jobs='jobs', mailing_budget='dollars',
                  campaign_coverage_pct='percent') if variant == 1 else
             dict(average_jobs='jobs', within_quarter_job_change='jobs',
                  mailing_budget='dollars', counselor_positions='positions'))
    return package(calculate(chosen), calculate(rows), units)


def suppression_target(variant):
    area, year, quarter, limit = ('36101', 2023, '3', 3) if variant == 1 else ('36067', 2022, '4', 5)
    with connect() as con:
        rows = con.execute('''SELECT industry_code, disclosure_code, CAST(qtrly_estabs AS BIGINT)
            FROM fact_qcew_quarterly_ny WHERE area_fips=? AND year=? AND qtr=?
              AND own_code='5' AND length(industry_code)=6 AND size_code='0'
            ORDER BY industry_code''', [area, year, quarter]).fetchall()
    assert len({r[0] for r in rows}) == len(rows)
    observed = [r for r in rows if r[1] != '-']
    assert observed and len(observed) < len(rows)

    def calculate(records):
        eligible = [r for r in records if r[2] <= limit]
        if variant == 1:
            return dict(small_industries=len(eligible), assessed_industries=len(records),
                        small_industry_share_pct=100 * len(eligible) / len(records),
                        outreach_budget=250 * len(eligible))
        return dict(priority_industries=len(eligible), planned_visits=2 * len(eligible),
                    establishments_per_priority_industry=sum(r[2] for r in eligible) / len(eligible),
                    priority_share_pct=100 * len(eligible) / len(records))

    units = (dict(small_industries='industries', assessed_industries='industries',
                  small_industry_share_pct='percent', outreach_budget='dollars') if variant == 1 else
             dict(priority_industries='industries', planned_visits='visits',
                  establishments_per_priority_industry='establishments per industry', priority_share_pct='percent'))
    return package(calculate(observed), calculate(rows), units)


def seasonal_target(variant):
    area, start, end = ('10580', '2023-06', '2023-08') if variant == 1 else ('15380', '2022-10', '2022-12')
    with connect() as con:
        rows = con.execute('''SELECT f.report_month, d.seasonal, f.value
            FROM fact_ces_monthly f JOIN dim_ces_series_ny d
              ON trim(f.series_id)=trim(d.series_id)
            WHERE d.state_code='36' AND d.area_code=? AND d.industry_code='00000000'
              AND d.data_type_code='01' AND f.report_month BETWEEN ? AND ?
            ORDER BY f.report_month, d.seasonal''', [area, start, end]).fetchall()
    chosen = [r for r in rows if r[1] == 'U']
    assert len(chosen) == 3 and len(rows) == 2 * len(chosen)

    def calculate(records):
        monthly = {}
        for month, _, value in records:
            monthly[month] = monthly.get(month, 0) + value * 1000
        jobs = list(monthly.values())
        if variant == 1:
            seats = math.ceil(max(jobs) / 1000)
            return dict(average_jobs=sum(jobs) / len(jobs), peak_jobs=max(jobs),
                        training_seats=seats, course_budget=seats * 80)
        return dict(average_jobs=sum(jobs) / len(jobs), minimum_jobs=min(jobs),
                    job_months=sum(jobs), service_budget=sum(jobs) * 0.5)

    units = (dict(average_jobs='jobs', peak_jobs='jobs', training_seats='seats', course_budget='dollars')
             if variant == 1 else dict(average_jobs='jobs', minimum_jobs='jobs',
                                     job_months='job-months', service_budget='dollars'))
    return package(calculate(chosen), calculate(rows), units)


def survey_target(variant):
    start, end = ('2020-01', '2022-12') if variant == 1 else ('2021-01', '2023-12')
    with connect() as con:
        rows = con.execute('''SELECT value FROM fact_empire_state_survey
            WHERE indicator_code='ASCDISA' AND report_month BETWEEN ? AND ?
            ORDER BY report_month''', [start, end]).fetchall()
    observed = [v for (v,) in rows if v is not None]
    filled = [v if v is not None else 0.0 for (v,) in rows]
    assert observed and len(observed) < len(filled)

    def quantile(values, p):
        values = sorted(values)
        rank = (len(values) - 1) * p
        low, high = math.floor(rank), math.ceil(rank)
        return values[low] + (values[high] - values[low]) * (rank - low)

    def calculate(values):
        if variant == 1:
            frequency = sum(v < 0 for v in values) / len(values)
            return dict(deterioration_share_pct=100 * frequency,
                        contingency_reserve=1200000 * frequency,
                        median_index=quantile(values, 0.5), lower_quartile_index=quantile(values, 0.25))
        frequency = sum(v >= 0 for v in values) / len(values)
        return dict(stable_or_improving_share_pct=100 * frequency,
                    routine_capacity_budget=900000 * frequency,
                    median_index=quantile(values, 0.5), upper_quartile_index=quantile(values, 0.75))

    units = (dict(deterioration_share_pct='percent', contingency_reserve='dollars',
                  median_index='index points', lower_quartile_index='index points') if variant == 1 else
             dict(stable_or_improving_share_pct='percent', routine_capacity_budget='dollars',
                  median_index='index points', upper_quartile_index='index points'))
    return package(calculate(observed), calculate(filled), units)


def emit(task_id, result):
    print(json.dumps({'task_id': task_id, **result}, sort_keys=True, separators=(',', ':')))

def survey_fd_target(variant):
    start, end = ('2024-01', '2025-12') if variant == 1 else ('2024-01', '2026-03')
    with connect() as con:
        rows = con.execute('''SELECT value FROM fact_empire_state_survey
            WHERE indicator_code='ASFDISA' AND report_month BETWEEN ? AND ?
            ORDER BY report_month''', [start, end]).fetchall()
    observed = [v for (v,) in rows if v is not None]
    filled = [v if v is not None else 0.0 for (v,) in rows]
    assert observed and len(observed) < len(filled)
    def quantile(values, p):
        values = sorted(values); rank = (len(values) - 1) * p
        low, high = math.floor(rank), math.ceil(rank)
        return values[low] + (values[high] - values[low]) * (rank - low)
    def calculate(values):
        if variant == 1:
            frequency = sum(v < 0 for v in values) / len(values)
            return dict(deterioration_share_pct=100 * frequency,
                        contingency_reserve=1200000 * frequency,
                        median_index=quantile(values, 0.5), lower_quartile_index=quantile(values, 0.25))
        frequency = sum(v >= 0 for v in values) / len(values)
        return dict(stable_or_improving_share_pct=100 * frequency,
                    routine_capacity_budget=900000 * frequency,
                    median_index=quantile(values, 0.5), upper_quartile_index=quantile(values, 0.75))
    units = (dict(deterioration_share_pct='percent', contingency_reserve='dollars', median_index='index points', lower_quartile_index='index points') if variant == 1 else dict(stable_or_improving_share_pct='percent', routine_capacity_budget='dollars', median_index='index points', upper_quartile_index='index points'))
    return package(calculate(observed), calculate(filled), units)
