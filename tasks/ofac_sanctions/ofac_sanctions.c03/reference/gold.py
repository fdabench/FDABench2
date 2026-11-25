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


SCENARIO_DIR = f"{_DATA_ROOT}/ofac_sanctions"
DB_PATH = f"{SCENARIO_DIR}/output/duckdb/ofac_sanctions.duckdb"
PDF_REL = "documents/enforcement_settlement/ofac_enforcement_pdfs/case_7b2cd5acba8808be.pdf"
CSV_REL = "datasets/enforcement_settlement/tables/fact_enforcement_violation/fact_enforcement_violation.csv"


def _int(value):
    return int(str(value).replace(",", ""))


def main():
    os.chdir(SCENARIO_DIR)
    con = duckdb.connect(DB_PATH, read_only=True)
    settlement = con.execute(
        """
        SELECT case_id, case_pdf_path
        FROM fact_enforcement_settlement
        WHERE lower(respondent_name) = 'microsoft corporation'
        ORDER BY settlement_date, case_id
        LIMIT 1
        """
    ).fetchone()
    assert settlement is not None
    case_id, case_pdf_path = settlement
    assert case_id == "7b2cd5acba8808be"
    assert case_pdf_path == f"output/{PDF_REL}"

    pdf_path = src(PDF_REL)
    pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(pdf_path).pages)
    text = " ".join(pdf_text.split())

    total_match = re.search(r"engaged in ([0-9,]+) apparent violations of multiple OFAC sanctions programs", text)
    assert total_match
    total = _int(total_match.group(1))

    split_anchor = text[text.find("In total, the Microsoft Entities"):]
    assert split_anchor
    split_patterns = [
        ("CACR", r"engaged in ([0-9,]+) apparent violations of .*?Cuban Assets Control Regulations.*?\(“CACR”\)"),
        ("ITSR", r";\s*([0-9,]+) apparent violations of [^;]*?Iranian Transactions and Sanctions Regulations.*?\(“ITSR”\)"),
        ("SySR", r";\s*([0-9,]+) apparent violations of [^;]*?Syrian Sanctions Regulations.*?\(“SySR”\)"),
        ("URSR", r";\s*and ([0-9,]+) apparent violations of [^;]*?Ukraine-/Russia Related Sanctions Regulations.*?\(“URSR”\)"),
    ]
    split = []
    for label, pattern in split_patterns:
        match = re.search(pattern, split_anchor)
        assert match, label
        split.append({"program": label, "apparent_violations": _int(match.group(1))})
    split_sum = sum(item["apparent_violations"] for item in split)
    assert total == split_sum == 1339

    csv_path = src(CSV_REL)
    with open(csv_path, newline="", encoding="utf-8") as fh:
        rows = [row for row in csv.DictReader(fh) if row.get("case_id") == case_id]
    assert len(rows) == 3
    structured_counts = [int(float(row["violation_count"])) for row in rows]
    assert structured_counts == [339, 339, 339]
    structured_sum = sum(structured_counts)
    unique_counts = sorted(set(structured_counts))
    duplicate_rows = len(structured_counts) - len(unique_counts)
    assert structured_sum == 1017
    assert duplicate_rows == 2
    assert total != structured_sum
    source_denominator_delta = total - structured_sum
    assert source_denominator_delta == 322

    naive_program_rows_total = structured_sum
    naive_three_program_split = [
        {"program": row["program_code"], "apparent_violations": int(float(row["violation_count"]))}
        for row in sorted(rows, key=lambda r: (r["program_code"], r["violation_seq"]))
    ]
    assert naive_program_rows_total != total
    assert naive_three_program_split != split

    fingerprints = {
        "pdf_total_apparent_violations": {"correct": total, "naive": naive_program_rows_total, "tol": 0, "context": "apparent violations"},
        "cacr_violation_count": {"correct": split[0]["apparent_violations"], "naive": 339, "tol": 0, "context": "CACR violations"},
        "itsr_violation_count": {"correct": split[1]["apparent_violations"], "naive": 339, "tol": 0, "context": "ITSR violations"},
        "sysr_violation_count": {"correct": split[2]["apparent_violations"], "naive": 339, "tol": 0, "context": "SySR violations"},
        "ursr_violation_count": {"correct": split[3]["apparent_violations"], "naive": 339, "tol": 0, "context": "URSR violations"},
        "pdf_program_count": {"correct": len(split), "naive": len(rows), "tol": 0, "context": "programs"},
        "pdf_program_split_sum": {"correct": split_sum, "naive": structured_sum, "tol": 0, "context": "program split"},
        "structured_duplicate_count": {"correct": duplicate_rows, "naive": 0, "tol": 0, "context": "duplicate rows"},
        "source_denominator_delta": {"correct": source_denominator_delta, "naive": 0, "tol": 0, "context": "denominator difference"},
    }
    answer = {
        "case_id": case_id,
        "total_apparent_violations": total,
        "program_split": split,
    }
    payload = {
        "task_id": "ofac_sanctions.c03",
        "answer": answer,
        "cross_check": "agree:Microsoft settlement PDF total and four-program split; structured CSV reconciliation shows three repeated 339 rows",
        "fingerprints": fingerprints,
    }
    print(json.dumps(payload, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
