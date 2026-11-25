"""Data-derived answers for the BK-REV-02 insured-depository asset screen."""
import csv
import json
import re
import subprocess
from datetime import datetime

from sources import src


def bk_rev_02_notice(document_number):
    relative = f"documents/regulation/cfpb_rules_fr/{document_number}"
    with open(src(relative + ".json", scenario="us_retail_banking_supervision")) as handle:
        metadata = json.load(handle)
    text = subprocess.run(
        ["pdftotext", "-raw", src(relative + ".pdf", scenario="us_retail_banking_supervision"), "-"],
        check=True, capture_output=True, text=True,
    ).stdout
    section = " ".join(text.rsplit("Paragraph 35(b)(2)(vi)(A).", 1)[1].split())
    clause = re.search(
        r"For calendar year (\d{4}), the asset threshold is \$([\d,]+)\. "
        r"A creditor that is an insured depository institution or insured credit union "
        r"that during calendar year \d{4} had assets of \$([\d,]+) or less on "
        r"([A-Z][a-z]+ \d+, \d{4}), satisfies this criterion", section,
    )
    if clause is None or clause[2] != clause[3]:
        raise ValueError("Missing insured-depository asset criterion")
    effective = datetime.fromisoformat(metadata["effective_on"])
    if effective.year != int(clause[1]):
        raise ValueError("Notice metadata and operative calendar year disagree")
    return {
        "ceiling_usd": int(clause[2].replace(",", "")),
        "snapshot": datetime.strptime(clause[4], "%B %d, %Y").strftime("%Y%m%d"),
        "effective_on": effective.date().isoformat(),
        "evidence_path": relative + ".pdf",
        "metadata_path": relative + ".json",
        "quote": clause[0],
    }


def bk_rev_02_rows(snapshot, state):
    relative = "datasets/bank_financials/tables/fact_fdic_financials_quarterly.csv"
    with open(src(relative, scenario="us_retail_banking_supervision"), newline="") as handle:
        rows = [row for row in csv.DictReader(handle)
                if row["REPDTE"] == snapshot and (state is None or row["STALP"] == state)]
    if not rows or len({row["CERT"] for row in rows}) != len(rows):
        raise ValueError("Expected one year-end filing per institution")
    return rows


def bk_rev_02_aggregate(rows, notice, variant):
    selected = [row for row in rows if int(row["ASSET"]) * 1000 <= notice["ceiling_usd"]]
    if not selected:
        raise ValueError("Empty asset-screen population")
    answer = {
        "screened_institutions": len(selected),
        "screened_assets_usd": sum(int(row["ASSET"]) for row in selected) * 1000,
        "screened_deposits_usd": sum(int(row["DEP"]) for row in selected) * 1000,
    }
    if variant == "c":
        answer.update(governing_notice=notice["evidence_path"], rule_effective_on=notice["effective_on"])
    elif variant == "n1":
        answer["screened_deposit_share_pct"] = round(
            sum(int(row["DEP"]) for row in selected) / sum(int(row["DEP"]) for row in rows) * 100, 6)
    elif variant == "n2":
        answer["largest_screened_assets_usd"] = max(int(row["ASSET"]) for row in selected) * 1000
    else:
        answer["asset_ceiling_usd"] = notice["ceiling_usd"]
    return answer


def bk_rev_02_gold(variant):
    context_date, state = {
        "p1": ("2024-09-12", None), "p2": ("2024-11-14", "MO"),
        "c": ("2025-05-06", None), "n1": ("2025-05-12", "IL"),
        "n2": ("2025-05-20", "NC"), "k": ("2024-09-12", None),
    }[variant]
    notices = {
        "old": bk_rev_02_notice("2023-28076"),
        "new": bk_rev_02_notice("2024-30653"),
    }
    period = max((key for key, notice in notices.items() if notice["effective_on"] <= context_date),
                 key=lambda key: notices[key]["effective_on"])
    snapshot = notices[period]["snapshot"]
    rows = bk_rev_02_rows(snapshot, state)
    alternatives = {key: bk_rev_02_aggregate(rows, notice, variant) for key, notice in notices.items()}
    answer = alternatives[period]
    naive = alternatives["old" if period == "new" else "new"]
    tolerances = {field: (0.1 if field == "screened_institutions" else
                          0.000001 if field == "screened_deposit_share_pct" else
                          1 if isinstance(value, (int, float)) else 0)
                  for field, value in answer.items()}
    fingerprints = {
        field: {"correct": value, "naive": naive[field], "tol": tolerances[field],
                "context": "Alternate insured-depository ceiling on the same year-end filings"}
        for field, value in answer.items()
    }
    gaps = [abs(value - naive[field]) / tolerances[field]
            for field, value in answer.items() if isinstance(value, (int, float))]
    if sum(gap >= 10 for gap in gaps) < 2:
        raise ValueError("Insufficient separation of the two rules")
    return {
        "answer": answer, "fingerprints": fingerprints,
        "old_rule_answer": alternatives["old"], "new_rule_answer": alternatives["new"],
        "period": period, "context_date": context_date, "state": state,
        "filing_date": datetime.strptime(snapshot, "%Y%m%d").date().isoformat(),
        "notices": notices,
    }


def bk_rev_02_emit(variant):
    result = bk_rev_02_gold(variant)
    print(json.dumps({"answer": result["answer"], "fingerprints": result["fingerprints"],
                      "naive": {field: item["naive"] for field, item in result["fingerprints"].items()}},
                     sort_keys=True))
