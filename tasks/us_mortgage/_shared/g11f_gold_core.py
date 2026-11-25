"""Runtime references for the three mortgage R2 supplement events."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path
import json
import math
import re

import duckdb
from pypdf import PdfReader


ROOT = Path(_DATA_ROOT) / "us_mortgage"
GUIDE = ROOT / "output/documents/methodology/mortgage_data_methodology/raw/hmda_filing_instructions_guide_2022.pdf"


def r2s_connection():
    connection = duckdb.connect(str(ROOT / "output/duckdb/us_mortgage.duckdb"), read_only=True)
    connection.execute("SET threads = 1")
    return connection


def r2s_guide_page(index):
    return " ".join(PdfReader(GUIDE).pages[index].extract_text().split())


def r2s_income_scale():
    text = r2s_guide_page(71)
    match = re.search(r"income amount is \$([\d,]+), enter (\d+)\. a\. Enter", text)
    if not match:
        raise ValueError("The filing guide no longer supplies the income conversion example")
    return int(match[1].replace(",", "")) / int(match[2])


def r2s_coapp_codes():
    text = r2s_guide_page(36).split("52 Sex of Co-")[1].split("53 Sex of Applicant")[0]
    entries = dict(re.findall(r"(\d+)\. (.*?)(?=\d+\. | Sex\s*$)", text))
    labels = {"Male", "Female", "Information not provided by applicant in mail, internet, or telephone application",
              "Co-applicant selected both male and female"}
    codes = sorted(code for code, label in entries.items() if label.strip() in labels)
    if len(codes) != len(labels):
        raise ValueError("The co-applicant status definitions changed")
    return codes


def r2s_result(answer, naive):
    tolerances = {field: (0.0001 if field.endswith("_pct") or field.endswith("_ratio") else
                          0.01 if isinstance(value, float) else 0)
                  for field, value in answer.items()}
    fingerprints = {field: {"correct": value, "naive": naive[field], "tol": tolerances[field],
                            "context": "Same requested population and computation, with only the event fact omitted."}
                    for field, value in answer.items()}
    return {"answer": answer, "naive": naive, "fingerprints": fingerprints}


def r2s_income(role):
    scale = r2s_income_scale()
    with r2s_connection() as c:
        if role == "src":
            row = c.execute("""SELECT count(*), median(try_cast(income AS DOUBLE)),
                quantile_cont(try_cast(income AS DOUBLE), 0.25),
                quantile_cont(try_cast(income AS DOUBLE), 0.75)
                FROM fact_hmda_applications WHERE activity_year='2022'
                AND action_taken='3' AND try_cast(income AS DOUBLE)>0""").fetchone()
            def summarize(multiplier):
                n, median, lower, upper = row
                return dict(denied_income_observations=n, median_annual_income_usd=round(median*multiplier, 2),
                            lower_quartile_income_usd=round(lower*multiplier, 2),
                            upper_quartile_income_usd=round(upper*multiplier, 2))
        elif role == "t1":
            def summarize(multiplier):
                n, eligible, amount, average = c.execute("""SELECT count(*),
                    count(*) FILTER(WHERE annual_income<=100000),
                    sum(amount) FILTER(WHERE annual_income<=100000),
                    avg(amount) FILTER(WHERE annual_income<=100000)
                    FROM (SELECT try_cast(income AS DOUBLE)*? AS annual_income,
                    try_cast(loan_amount AS DOUBLE) AS amount FROM fact_hmda_applications
                    WHERE activity_year='2023' AND action_taken='1'
                    AND try_cast(income AS DOUBLE)>0)""", [multiplier]).fetchone()
                return dict(eligible_originations=eligible, eligible_principal_usd=round(amount, 2),
                            eligible_share_pct=round(100*eligible/n, 4),
                            average_eligible_loan_usd=round(average, 2))
        else:
            def summarize(multiplier):
                n, flagged, amount = c.execute("""SELECT count(*),
                    count(*) FILTER(WHERE amount>5*annual_income),
                    sum(amount) FILTER(WHERE amount>5*annual_income) FROM
                    (SELECT try_cast(income AS DOUBLE)*? AS annual_income,
                    try_cast(loan_amount AS DOUBLE) AS amount FROM fact_hmda_applications
                    WHERE activity_year='2024' AND action_taken='1'
                    AND try_cast(income AS DOUBLE)>0)""", [multiplier]).fetchone()
                return dict(review_originations=flagged, review_principal_usd=round(amount, 2),
                            review_share_pct=round(100*flagged/n, 4), review_budget_usd=60*flagged)
        return r2s_result(summarize(scale), summarize(1))


def r2s_coapp(role):
    codes = r2s_coapp_codes()
    with r2s_connection() as c:
        year = {"src": "2022", "t1": "2023", "t2": "2024"}[role]
        rows = c.execute("""SELECT a.action_taken, try_cast(a.loan_amount AS DOUBLE),
            b.co_applicant_sex, b.co_applicant_age FROM fact_hmda_applications a
            JOIN dim_borrower_segment b USING(borrower_segment_id)
            WHERE a.activity_year=?""", [year]).fetchall()
        def summarize(use_status):
            joint = [r for r in rows if (r[2] in codes if use_status else r[3] is not None)]
            if role == "src":
                missing = [r for r in joint if r[3] is None]
                return dict(joint_age_gap_applications=len(missing),
                            joint_age_gap_principal_usd=round(sum(r[1] for r in missing), 2),
                            joint_age_gap_pct=round(100*len(missing)/len(joint), 4),
                            joint_age_observations=sum(r[3] is not None for r in joint))
            if role == "t1":
                decision = [r for r in joint if r[0] in ("1", "3")]
                denied = [r for r in decision if r[0] == "3"]
                return dict(joint_decision_count=len(decision), joint_denial_count=len(denied),
                            joint_denial_rate_pct=round(100*len(denied)/len(decision), 4),
                            joint_denied_amount_usd=round(sum(r[1] for r in denied), 2))
            originated = [r for r in joint if r[0] == "1"]
            return dict(outreach_households=len(originated),
                        outreach_principal_usd=round(sum(r[1] for r in originated), 2),
                        mailing_batches=math.ceil(len(originated)/250), mailing_budget_usd=45*len(originated))
        return r2s_result(summarize(True), summarize(False))


def r2s_lender(role):
    year = {"src": "2022", "t1": "2020", "t2": "2021"}[role]
    with r2s_connection() as c:
        if role == "src":
            rows = c.execute("""SELECT a.lender_id, count(*), sum(try_cast(a.loan_amount AS DOUBLE)),
                l.lender_id IS NOT NULL AS matched FROM fact_hmda_applications a
                LEFT JOIN dim_lender_yearly l ON a.lender_id=l.lender_id
                AND a.activity_year=l.activity_year WHERE a.activity_year=? AND a.action_taken='1'
                GROUP BY a.lender_id, matched ORDER BY a.lender_id""", [year]).fetchall()
            def summarize(retain_unmatched):
                population = rows if retain_unmatched else [r for r in rows if r[3]]
                missing = [r for r in population if not r[3]]
                return dict(unmatched_lender_ids=[r[0] for r in missing],
                            unlinked_originations=sum(r[1] for r in missing),
                            unlinked_principal_usd=round(sum(r[2] for r in missing), 2),
                            annual_asset_coverage_pct=round(100*sum(r[1] for r in population if r[3])/
                                                           sum(r[1] for r in population), 4))
        elif role == "t1":
            def summarize(retain_unmatched):
                join = "LEFT JOIN" if retain_unmatched else "JOIN"
                n, total, high_n, high_amount = c.execute(f"""SELECT count(*),
                    sum(try_cast(a.loan_amount AS DOUBLE)),
                    count(*) FILTER(WHERE try_cast(l.total_assets_thousands AS DOUBLE)>=10000000),
                    sum(try_cast(a.loan_amount AS DOUBLE)) FILTER
                    (WHERE try_cast(l.total_assets_thousands AS DOUBLE)>=10000000)
                    FROM fact_hmda_applications a {join} dim_lender_yearly l
                    ON a.lender_id=l.lender_id AND a.activity_year=l.activity_year
                    WHERE a.activity_year=? AND a.action_taken='1'""", [year]).fetchone()
                return dict(large_lender_originations=high_n, large_lender_principal_usd=round(high_amount, 2),
                            large_lender_count_share_pct=round(100*high_n/n, 4),
                            large_lender_dollar_share_pct=round(100*high_amount/total, 4))
        else:
            def summarize(retain_unmatched):
                join = "LEFT JOIN" if retain_unmatched else "JOIN"
                n, amount = c.execute(f"""SELECT count(*), sum(try_cast(a.loan_amount AS DOUBLE))
                    FROM fact_hmda_applications a {join} dim_lender_yearly l
                    ON a.lender_id=l.lender_id AND a.activity_year=l.activity_year
                    WHERE a.activity_year=? AND a.action_taken='1' AND
                    (try_cast(l.total_assets_thousands AS DOUBLE)<1000000 OR
                    try_cast(l.total_assets_thousands AS DOUBLE) IS NULL)""", [year]).fetchone()
                return dict(diligence_applications=n, diligence_balance_usd=round(amount, 2),
                            diligence_budget_usd=90*n, diligence_batches=math.ceil(n/100))
        return r2s_result(summarize(True), summarize(False))


def r2s_run(task_id):
    event_number, role = task_id.rsplit("_", 2)[-2:]
    computation = {"01": r2s_income, "02": r2s_coapp, "03": r2s_lender}[event_number]
    print(json.dumps({"task_id": task_id, **computation(role)}, sort_keys=True, separators=(",", ":")))
