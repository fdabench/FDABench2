"""Runtime reference calculations for the batch banking supplement."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
from pathlib import Path

import duckdb
from bs4 import BeautifulSoup


def r2s_connect():
    root = Path(__file__).resolve().parents[3]
    workspace = Path(_DATA_ROOT) / "us_retail_banking_supervision"
    return duckdb.connect(
        str(workspace / "output/duckdb/us_retail_banking_supervision.duckdb"),
        read_only=True,
    ), workspace


def r2s_row(con, query, parameters=()):
    result = con.execute(query, parameters)
    return dict(zip([column[0] for column in result.description], result.fetchone()))


def r2s_bank(con, role, naive=False):
    if role == "src":
        historical_state = "d.state_code" if naive else "f.STALP"
        return r2s_row(con, f"""
            WITH latest AS (
                SELECT CERT, arg_max(STALP, REPDTE) state
                FROM fact_fdic_financials_quarterly GROUP BY CERT
            ), latest_check AS (
                SELECT count(*) FILTER (WHERE l.state <> d.state_code) n
                FROM latest l JOIN dim_bank_institution d ON l.CERT=d.fdic_cert
            )
            SELECT count(*) comparison_banks,
                   count(*) FILTER (WHERE {historical_state}<>d.state_code) historical_disagreements,
                   100.0*count(*) FILTER (WHERE {historical_state}<>d.state_code)/count(*) disagreement_pct,
                   (SELECT n FROM latest_check) latest_disagreements
            FROM fact_fdic_financials_quarterly f
            JOIN dim_bank_institution d ON f.CERT=d.fdic_cert
            WHERE f.REPDTE='20240331'
        """)
    state = "d.state_code" if naive else "f.STALP"
    if role == "t1":
        return r2s_row(con, f"""
            SELECT count(*) FILTER (WHERE {state}='NV') institution_count,
                   sum(cast(f.ASSET AS DOUBLE)) FILTER (WHERE {state}='NV')/1000 assets_million,
                   100.0*sum(cast(f.ASSET AS DOUBLE)) FILTER (WHERE {state}='NV')/
                       sum(cast(f.ASSET AS DOUBLE)) national_asset_share_pct,
                   avg(cast(f.ASSET AS DOUBLE)) FILTER (WHERE {state}='NV')/1000 mean_assets_million
            FROM fact_fdic_financials_quarterly f
            JOIN dim_bank_institution d ON f.CERT=d.fdic_cert
            WHERE f.REPDTE='20191231'
        """)
    return r2s_row(con, f"""
        WITH totals AS (
            SELECT sum(cast(f.DEP AS DOUBLE)) FILTER (WHERE {state}='TX')/1000 tx,
                   sum(cast(f.DEP AS DOUBLE)) FILTER (WHERE {state}='AZ')/1000 az
            FROM fact_fdic_financials_quarterly f
            JOIN dim_bank_institution d ON f.CERT=d.fdic_cert
            WHERE f.REPDTE='20211231'
        )
        SELECT tx texas_deposits_million, az arizona_deposits_million,
               tx-az deposit_gap_million, tx/az deposit_ratio FROM totals
    """)


def r2s_promotion_column(workspace):
    document = workspace / "output/documents/card_terms/tccp_data_dictionary.html"
    soup = BeautifulSoup(document.read_text(), "html.parser")
    for row in soup.select("tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) > 1 and "temporary promotional Balance Transfer rate" in cells[1].get_text():
            return cells[0].get_text(" ", strip=True).rstrip("?") + "?"
    raise ValueError("The archived dictionary no longer identifies the promotional transfer flag")


def r2s_card(con, workspace, role, naive=False):
    promotion = r2s_promotion_column(workspace).replace('"', '""')
    if role == "src":
        paid = f'"{promotion}"=\'Yes\'' if naive else '"Balance Transfer Fees?"=\'Yes\''
        return r2s_row(con, f"""
            SELECT count(*) FILTER (WHERE {paid}) fee_charging_plans,
                   count(*) FILTER (WHERE "{promotion}"='Yes') promotional_plans,
                   count(*) FILTER (WHERE {paid} AND "{promotion}"='Yes') overlapping_plans,
                   100.0*count(*) FILTER (WHERE {paid} AND "{promotion}"='Yes')/
                       count(*) FILTER (WHERE {paid}) promotion_coverage_pct
            FROM fact_cc_terms_survey
            WHERE "Report Date"='2025-12-31'
              AND "Institution Name"='Capital One, National Association'
        """)
    extra = f'AND "{promotion}"=\'Yes\'' if naive else ""
    if role == "t1":
        return r2s_row(con, f"""
            SELECT count(*) priced_products,
                   100*avg(cast("Balance Transfer Fee (%)" AS DOUBLE)) mean_transfer_fee_pct,
                   100*max(cast("Balance Transfer Fee (%)" AS DOUBLE)) highest_transfer_fee_pct,
                   count(DISTINCT "Institution Name") represented_issuers
            FROM fact_cc_terms_survey
            WHERE "Report Date"='2025-12-31' AND "Issued by Top 25 Institution"='False'
              AND "Balance Transfer Fees?"='Yes' AND "Balance Transfer Fee (%)" IS NOT NULL
              {extra}
        """)
    paid = f'"Balance Transfer Fees?"=\'Yes\' {extra}'
    return r2s_row(con, f"""
        SELECT count(*) catalog_products,
               count(*) FILTER (WHERE {paid}) charged_products,
               count(*)-count(*) FILTER (WHERE {paid}) uncharged_products,
               100.0*count(*) FILTER (WHERE {paid})/count(*) charged_share_pct
        FROM fact_cc_terms_survey
        WHERE "Report Date"='2025-12-31'
          AND "Institution Name"='Jpmorgan Chase Bank, National Association'
    """)


def r2s_taxonomy(con, role, naive=False):
    if role == "src":
        join = "d.label=s.label AND d.parent_label=s.parent_label" if naive else "d.label=s.label"
        return r2s_row(con, f"""
            WITH selected AS (
                SELECT * FROM dim_complaint_taxonomy_version
                WHERE taxonomy_kind='issue' AND parent_label='Checking or savings account'
            ), coverage AS (
                SELECT s.label, count(*) n
                FROM selected s JOIN dim_complaint_taxonomy_version d ON {join}
                WHERE d.taxonomy_kind='issue' GROUP BY s.label
            )
            SELECT count(*) catalog_issue_labels,
                   count(*) FILTER (WHERE n>1) reused_labels,
                   sum(n) matching_directory_entries,
                   max(n) widest_product_coverage FROM coverage
        """)
    parent = "" if naive else 'AND d.parent_label=c."Product"'
    if role == "t1":
        return r2s_row(con, f"""
            SELECT count(*) FILTER (WHERE d.effective_from>='2020-01-01') recent_issue_complaints,
                   100.0*count(*) FILTER (WHERE d.effective_from>='2020-01-01')/count(*) recent_issue_share_pct,
                   count(DISTINCT CASE WHEN d.effective_from>='2020-01-01' THEN c."Company" END) affected_companies,
                   100.0*count(*) FILTER (WHERE d.effective_from>='2020-01-01' AND c."Timely response?"='No')/
                       count(*) FILTER (WHERE d.effective_from>='2020-01-01') late_response_share_pct
            FROM cfpb_complaints c JOIN dim_complaint_taxonomy_version d
              ON d.taxonomy_kind='issue' AND d.label=c."Issue" {parent}
            WHERE c."Product"='Mortgage' AND c.year=2024
        """)
    return r2s_row(con, f"""
        SELECT c."Issue" leading_issue, count(*) annual_complaints,
               max(d.complaint_count) catalog_lifetime_complaints,
               100.0*count(*)/sum(count(*)) OVER () annual_issue_share_pct
        FROM cfpb_complaints c JOIN dim_complaint_taxonomy_version d
          ON d.taxonomy_kind='issue' AND d.label=c."Issue" {parent}
        WHERE c."Product"='Vehicle loan or lease' AND c.year=2023
        GROUP BY c."Issue" ORDER BY annual_complaints DESC, leading_issue LIMIT 1
    """)


def r2s_evaluate(task_id):
    suffix = task_id.split("_r2s_", 1)[1]
    event, role = suffix.split("_")
    if event not in {"01", "02", "03"} or role not in {"src", "t1", "t2"}:
        raise ValueError(task_id)
    con, workspace = r2s_connect()
    try:
        if event == "01":
            calculate = lambda naive: r2s_bank(con, role, naive)
        elif event == "02":
            calculate = lambda naive: r2s_card(con, workspace, role, naive)
        else:
            calculate = lambda naive: r2s_taxonomy(con, role, naive)
        answer, naive = calculate(False), calculate(True)
        return {
            "answer": {k: round(v, 6) if isinstance(v, float) else v for k, v in answer.items()},
            "naive": {k: round(v, 6) if isinstance(v, float) else v for k, v in naive.items()},
        }
    finally:
        con.close()


def r2s_main(task_id):
    print(json.dumps(r2s_evaluate(task_id), sort_keys=True, separators=(",", ":")))
