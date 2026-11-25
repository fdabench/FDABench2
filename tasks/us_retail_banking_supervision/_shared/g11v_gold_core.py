"""Runtime computations for the BK-R2-13 revision tasks."""
import csv
import json
import re
from datetime import datetime

import duckdb

from sources import src


def bk_r2_13_notice(year):
    notice_id = {2020: "2019-27522", 2025: "2024-30652"}[year]
    relative = f"documents/regulation/cfpb_rules_fr/{notice_id}.json"
    with open(src(relative, scenario="us_retail_banking_supervision"), encoding="utf-8") as handle:
        notice = json.load(handle)
    clause = re.search(
        r"assets of \$(\d+) million or less as of ([A-Z][a-z]+ \d+, \d{4}),? "
        r"are exempt from collecting data in (\d{4})", notice["abstract"]
    )
    if clause is None or int(clause[3]) != year or notice["effective_on"] != f"{year}-01-01":
        raise ValueError("Missing applicable Regulation C exemption clause")
    return int(clause[1]) * 1000, datetime.strptime(clause[2], "%B %d, %Y").strftime("%Y%m%d")


def bk_r2_13_snapshot(snapshot, state=None):
    relative = "datasets/bank_financials/tables/fact_fdic_financials_quarterly.csv"
    with open(src(relative, scenario="us_retail_banking_supervision"), newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle)
                if row["REPDTE"] == snapshot and (state is None or row["STALP"] == state)]
    if not rows or len({row["CERT"] for row in rows}) != len(rows):
        raise ValueError("Snapshot must contain one filing per institution")
    return rows


def bk_r2_13_aggregate(rows, cutoff, profile=False):
    eligible = [row for row in rows if int(row["ASSET"]) <= cutoff]
    answer = {
        "exempt_institutions": len(eligible),
        "exempt_assets_usd": sum(int(row["ASSET"]) for row in eligible) * 1000,
        "largest_exempt_assets_usd": max(int(row["ASSET"]) for row in eligible) * 1000,
    }
    if profile:
        bank, = [row for row in rows if row["CERT"] == "17205"]
        answer["reviewed_bank_assessment"] = (
            "Eligible for the asset-size exemption" if int(bank["ASSET"]) <= cutoff
            else "Not eligible for the asset-size exemption"
        )
    else:
        answer["exempt_deposits_usd"] = sum(int(row["DEP"]) for row in eligible) * 1000
    return answer


def bk_r2_13_gold(role):
    year = 2025 if role == "C" else 2020
    cutoff, snapshot = bk_r2_13_notice(year)
    state = "TX" if role == "P" else None
    rows = bk_r2_13_snapshot(snapshot, state)
    answer = bk_r2_13_aggregate(rows, cutoff, profile=role == "C")
    other_cutoff, _ = bk_r2_13_notice(2020 if year == 2025 else 2025)
    naive = bk_r2_13_aggregate(rows, other_cutoff, profile=role == "C")

    with duckdb.connect(src("duckdb/us_retail_banking_supervision.duckdb",
                            scenario="us_retail_banking_supervision"), read_only=True) as connection:
        warehouse = connection.execute(
            """SELECT COUNT(*), SUM(CAST(ASSET AS BIGINT)), MAX(CAST(ASSET AS BIGINT)),
                      SUM(CAST(DEP AS BIGINT))
               FROM fact_fdic_financials_quarterly
               WHERE REPDTE = ? AND (? IS NULL OR STALP = ?)
                 AND CAST(ASSET AS BIGINT) <= ?""", [snapshot, state, state, cutoff]
        ).fetchone()
    expected = (answer["exempt_institutions"], answer["exempt_assets_usd"],
                answer["largest_exempt_assets_usd"])
    assert expected == (warehouse[0], warehouse[1] * 1000, warehouse[2] * 1000)
    if role != "C":
        assert answer["exempt_deposits_usd"] == warehouse[3] * 1000
    else:
        assert sum(int(row["DEP"]) for row in rows if int(row["ASSET"]) <= cutoff) == warehouse[3]
    fingerprints = {
        field: {"correct": value, "naive": naive[field], "tol": 0,
                "context": f"{snapshot}, {state or 'national'}; alternate reporting-year asset exemption"}
        for field, value in answer.items()
    }
    assert all(item["correct"] != item["naive"] for item in fingerprints.values())
    return {"answer": answer, "fingerprints": fingerprints,
            "cross_check": "agree: notice-derived exemption, FDIC CSV and warehouse aggregate"}

def bk_r2_13_revision_gold(role):
    year = 2025 if role == "C" else 2020
    cutoff, snapshot = bk_r2_13_notice(year)
    state = "TX" if role == "P" else None
    rows = bk_r2_13_snapshot(snapshot, state)
    if role == "C":
        with open(src("datasets/regulation/fact_federal_register_notice.csv", scenario="us_retail_banking_supervision"), encoding="utf-8") as evidence_handle:
            evidence_rows = list(csv.DictReader(evidence_handle))
        if not any(r.get("document_number") in {"2019-27522", "2024-30652"} for r in evidence_rows):
            raise ValueError("Federal Register evidence is unavailable")
    def agg(c):
        e=[r for r in rows if int(r["ASSET"])<=c]
        return {"exempt_institutions":len(e), "exempt_deposits_usd":sum(int(r["DEP"]) for r in e)*1000,
                "exempt_assets_usd":sum(int(r["ASSET"]) for r in e)*1000}
    answer=agg(cutoff); other=agg(47000 if cutoff==58000 else 58000)
    with duckdb.connect(src("duckdb/us_retail_banking_supervision.duckdb",
                            scenario="us_retail_banking_supervision"), read_only=True) as connection:
        warehouse = connection.execute(
            """SELECT COUNT(*), SUM(CAST(DEP AS BIGINT)), SUM(CAST(ASSET AS BIGINT))
               FROM fact_fdic_financials_quarterly
               WHERE REPDTE = ? AND (? IS NULL OR STALP = ?)
                 AND CAST(ASSET AS BIGINT) <= ?""",
            [snapshot, state, state, cutoff]).fetchone()
    assert answer["exempt_institutions"] == warehouse[0]
    assert answer["exempt_deposits_usd"] == warehouse[1] * 1000
    assert answer["exempt_assets_usd"] == warehouse[2] * 1000
    if role == "C":
        answer["rule_effective_on"]="2025-01-01"; answer["filing_date"]="2024-12-31"
    else:
        answer["rule_effective_on"]="2020-01-01"; answer["filing_date"]="2019-12-31"
    fp={k:{"correct":v,"naive":other[k],"tol":0,"context":"notice-derived Regulation C threshold and FDIC snapshot"} for k,v in answer.items() if k in other}
    return {"answer":answer,"fingerprints":fp,"cross_check":"notice and FDIC CSV runtime aggregate agree"}

def emit_revision(role):
    print(json.dumps(bk_r2_13_revision_gold(role), sort_keys=True))


def g11s_bk_r2_13_notice(document_number):
    relative = f"documents/regulation/cfpb_rules_fr/{document_number}.json"
    with open(src(relative, scenario="us_retail_banking_supervision"), encoding="utf-8") as handle:
        notice = json.load(handle)
    clause = re.search(
        r"assets of \$(\d+) million or less as of ([A-Z][a-z]+ \d+, \d{4}),? "
        r"are exempt from collecting data in (\d{4})", notice["abstract"]
    )
    if clause is None:
        raise ValueError("The notice must state the asset exemption and reference date")
    effective = datetime.fromisoformat(notice["effective_on"])
    if effective.year != int(clause[3]):
        raise ValueError("The notice's effective date and collection year disagree")
    return {
        "cutoff_thousands": int(clause[1]) * 1000,
        "snapshot": datetime.strptime(clause[2], "%B %d, %Y").strftime("%Y%m%d"),
        "effective_on": effective.date().isoformat(),
        "evidence_path": relative,
    }


def g11s_bk_r2_13_aggregate(rows, notice, variant):
    eligible = [row for row in rows if int(row["ASSET"]) <= notice["cutoff_thousands"]]
    if not eligible:
        raise ValueError("The requested population has no exempt institutions")
    answer = {
        "exempt_institutions": len(eligible),
        "exempt_assets_usd": sum(int(row["ASSET"]) for row in eligible) * 1000,
        "exempt_deposits_usd": sum(int(row["DEP"]) for row in eligible) * 1000,
    }
    if variant == "c":
        answer["rule_effective_on"] = notice["effective_on"]
        answer["governing_notice"] = notice["evidence_path"]
    elif variant == "n1":
        total_deposits = sum(int(row["DEP"]) for row in rows) * 1000
        answer["exempt_deposit_share_pct"] = round(
            answer["exempt_deposits_usd"] / total_deposits * 100, 6
        )
    else:
        answer["largest_exempt_assets_usd"] = max(int(row["ASSET"]) for row in eligible) * 1000
    return answer


def g11s_bk_r2_13_gold(variant):
    state = {"c": None, "n1": "TX", "n2": "IL", "k": None}[variant]
    notices = {
        "old": g11s_bk_r2_13_notice("2019-27522"),
        "new": g11s_bk_r2_13_notice("2024-30652"),
    }
    period = "old" if variant == "k" else "new"
    other_period = "new" if period == "old" else "old"
    snapshot = notices[period]["snapshot"]
    rows = bk_r2_13_snapshot(snapshot, state)
    alternatives = {
        key: g11s_bk_r2_13_aggregate(rows, notice, variant)
        for key, notice in notices.items()
    }
    answer, naive = alternatives[period], alternatives[other_period]
    tolerances = {
        field: (0.1 if field == "exempt_institutions" else
                0.000001 if field == "exempt_deposit_share_pct" else
                1 if isinstance(value, (int, float)) else 0)
        for field, value in answer.items()
    }
    fingerprints = {
        field: {
            "correct": value, "naive": naive[field], "tol": tolerances[field],
            "context": f"{snapshot}, {state or 'national'}; alternate threshold on the same filings",
        }
        for field, value in answer.items()
    }
    gaps = [abs(value - naive[field]) / tolerances[field]
            for field, value in answer.items() if isinstance(value, (int, float))]
    if sum(gap >= 10 for gap in gaps) < 2:
        raise ValueError("The alternate threshold does not separate enough answer fields")
    return {
        "answer": answer, "fingerprints": fingerprints,
        "old_rule_answer": alternatives["old"], "new_rule_answer": alternatives["new"],
        "evidence": {key: notice["evidence_path"] for key, notice in notices.items()},
        "filing_date": datetime.strptime(snapshot, "%Y%m%d").date().isoformat(),
    }
