#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os
import re
import sys

import duckdb
from pypdf import PdfReader

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
os.environ.setdefault("DATA_SPACE", "ofac_sanctions")
from sources import src

os.chdir(f"{_DATA_ROOT}/ofac_sanctions")

CSV_REL = "datasets/enforcement_settlement/tables/ofac_enforcement_actions/fact_enforcement_settlement.csv"
csv_path = src(CSV_REL)

with open(csv_path, "r", encoding="utf-8-sig", newline="") as handle:
    rows = list(csv.DictReader(handle))


def penalty_number(raw):
    text = (raw or "").strip().replace(",", "")
    return float(text) if text else None


def document_heading(case_id, rel_path):
    rel_path = rel_path[7:] if rel_path.startswith("output/") else rel_path
    path = src(rel_path)
    text = PdfReader(path).pages[0].extract_text() or ""
    text = re.sub(r"\s+", " ", text)
    text = text.replace("OF AC", "OFAC").replace("Well s", "Wells")
    match = re.search(r"OFAC\s+Settles\s+with\s+(.+?)\s+for\s+\$", text, re.I | re.S)
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip()
    match = re.search(r"(?:Multiple Sanctions Programs|Sanctions Programs):\s*([^\n(]+?)\s*\(", text, re.I)
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip()
    raise AssertionError(f"respondent heading not found for {case_id}")


settlement_2023 = []
for row in rows:
    if str(row.get("year", "")).strip() != "2023":
        continue
    amount = penalty_number(row.get("penalty_amount_usd"))
    assert amount is not None
    settlement_2023.append({"case_id": row["case_id"], "amount": amount, "row": row})

ranked = sorted(settlement_2023, key=lambda x: (-x["amount"], x["case_id"]))[:5]

ranked_cases = []
warehouse_ranked_cases = []
for item in ranked:
    row = item["row"]
    heading = document_heading(row["case_id"], row["case_pdf_path"])
    amount = item["amount"]
    penalty = int(amount) if amount.is_integer() else round(amount, 2)
    ranked_cases.append({"case_id": row["case_id"], "respondent": heading, "penalty_usd": penalty})
    warehouse_ranked_cases.append({"case_id": row["case_id"], "respondent": row["respondent_name"], "penalty_usd": penalty})

reference_paths = {
    "2e5394e5869980ec": "documents/enforcement_settlement/ofac_enforcement_pdfs/case_2e5394e5869980ec.pdf",
    "0b32a96d0ff964e2": "documents/enforcement_settlement/ofac_enforcement_pdfs/case_0b32a96d0ff964e2.pdf",
}
document_checks = [
    {"case_id": case_id, "respondent_heading": document_heading(case_id, reference_paths[case_id])}
    for case_id in sorted(reference_paths)
]

assert warehouse_ranked_cases != ranked_cases


naive_ranked = sorted(
    [r for r in rows if str(r.get("year", "")).strip() == "2023"],
    key=lambda r: (r.get("penalty_amount_usd") or ""),
    reverse=True,
)[:5]
naive_sum = sum(penalty_number(r.get("penalty_amount_usd")) or 0 for r in naive_ranked)
correct_sum = sum(x["amount"] for x in ranked)
naive_min = min(penalty_number(r.get("penalty_amount_usd")) or 0 for r in naive_ranked)
correct_min = min(x["amount"] for x in ranked)
malformed_name_rows = sum("&nbsp;" in (item["row"].get("respondent_name") or "") for item in settlement_2023)

assert [r["case_id"] for r in naive_ranked] != [x["case_id"] for x in ranked]
assert correct_min != naive_min

con = duckdb.connect("output/duckdb/ofac_sanctions.duckdb", read_only=True)
check_rows = con.execute(
    """
    SELECT case_id,
           CAST(regexp_replace(penalty_amount_usd, ',', '', 'g') AS DOUBLE) AS amount
    FROM read_csv(?, header=true, nullstr='')
    WHERE year = 2023
    ORDER BY amount DESC, case_id ASC
    LIMIT 5
    """,
    [csv_path],
).fetchall()
con.close()
assert [r[0] for r in check_rows] == [x["case_id"] for x in ranked]
assert [float(r[1]) for r in check_rows] == [x["amount"] for x in ranked]

answer = {"ranked_cases": ranked_cases, "document_checks": document_checks, "top_five_penalties": round(correct_sum, 2), "fifth_penalty": correct_min}
fingerprints = {
    "fp_2023_settlement_rows": {"correct": len(settlement_2023), "naive": None, "tol": 0, "context": "2023 settlement rows"},
    "fp_rank1_penalty_usd": {"correct": ranked[0]["amount"], "naive": None, "tol": 0, "context": "rank-1 penalty USD"},
    "fp_rank2_penalty_usd": {"correct": ranked[1]["amount"], "naive": None, "tol": 0, "context": "rank-2 penalty USD"},
    "fp_rank3_penalty_usd": {"correct": ranked[2]["amount"], "naive": None, "tol": 0, "context": "rank-3 penalty USD"},
    "fp_rank4_penalty_usd": {"correct": ranked[3]["amount"], "naive": None, "tol": 0, "context": "rank-4 penalty USD"},
    "fp_ranked_top5_sum_usd": {"correct": correct_sum, "naive": naive_sum, "tol": 0.01, "context": "top-five USD"},
    "fp_ranked_fifth_penalty_usd": {"correct": correct_min, "naive": naive_min, "tol": 0, "context": "ranked penalty USD"},
    "fp_malformed_name_rows": {"correct": malformed_name_rows, "naive": None, "tol": 0, "context": "respondent name rows"},
    "fp_reference_documents_checked": {"correct": len(document_checks), "naive": 0, "tol": 0, "context": "document checks"},
}
assert fingerprints["fp_ranked_top5_sum_usd"]["correct"] != fingerprints["fp_ranked_top5_sum_usd"]["naive"]
assert fingerprints["fp_ranked_fifth_penalty_usd"]["correct"] != fingerprints["fp_ranked_fifth_penalty_usd"]["naive"]
print(json.dumps({"task_id": "ofac_sanctions.c08", "answer": answer,
                  "cross_check": "agree:CSV numeric ranking and DuckDB read_csv; PDF page-1 headings",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
