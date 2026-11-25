import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os
import re
import sys
from datetime import datetime

import duckdb

TASK_ID = "us_retail_banking_supervision.c04"
os.chdir(f"{_DATA_ROOT}/us_retail_banking_supervision")
os.environ.setdefault("DATA_SPACE", "us_retail_banking_supervision")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
from sources import src

DB_PATH = f"{_DATA_ROOT}/us_retail_banking_supervision/output/duckdb/us_retail_banking_supervision.duckdb"


def _rule_values():
    asset_doc = json.load(open(src("documents/regulation/cfpb_rules_fr/2019-27522.json"), encoding="utf-8"))
    closed_doc = json.load(open(src("documents/regulation/cfpb_rules_fr/2020-08409.json"), encoding="utf-8"))
    asset_effective = asset_doc["effective_on"]
    closed_effective = closed_doc["effective_on"]
    m = re.search(r"threshold is adjusted to \$(\d+) million from \$(\d+) million", asset_doc["abstract"])
    assert m, "asset threshold wording missing"
    asset_new_m, asset_old_m = map(int, m.groups())
    m = re.search(r"fewer than (\d+) closed-end mortgage loans", closed_doc["abstract"])
    assert m, "closed-end threshold wording missing"
    closed_new = int(m.group(1))
    closed_old = 25
    return asset_effective, closed_effective, asset_old_m * 1_000_000, asset_new_m * 1_000_000, closed_old, closed_new


def _rows(asset_switch, closed_switch, asset_old, asset_new, closed_old, closed_new, records):
    quarters = sorted({r["REPDTE"] for r in records if "2019" <= r["REPDTE"][:4] <= "2021"})
    assert quarters == [
        "20190331", "20190630", "20190930", "20191231", "20200331", "20200630",
        "20200930", "20201231", "20210331", "20210630", "20210930", "20211231",
    ]
    counts = {q: sum(1 for r in records if r["REPDTE"] == q) for q in quarters}
    out = []
    for q in quarters:
        qdate = datetime.strptime(q, "%Y%m%d").date().isoformat()
        asset_threshold = asset_new if qdate >= asset_switch else asset_old
        closed_threshold = closed_new if qdate >= closed_switch else closed_old
        if qdate < asset_switch:
            regime = "pre_2020_rules"
        elif qdate < closed_switch:
            regime = f"asset_{asset_new // 1_000_000}m_closed_end_25"
        else:
            regime = f"asset_{asset_new // 1_000_000}m_closed_end_100"
        out.append({
            "quarter": qdate,
            "regime": regime,
            "asset_threshold_usd": asset_threshold,
            "closed_end_threshold_loans": closed_threshold,
            "fdic_snapshot_rows": counts[q],
        })
    return out


def main():
    asset_switch, closed_switch, asset_old, asset_new, closed_old, closed_new = _rule_values()
    records = list(csv.DictReader(open(src("datasets/bank_financials/tables/fact_fdic_financials_quarterly.csv"), newline="", encoding="utf-8")))
    correct_rows = _rows(asset_switch, closed_switch, asset_old, asset_new, closed_old, closed_new, records)
    asset_doc = json.load(open(src("documents/regulation/cfpb_rules_fr/2019-27522.json"), encoding="utf-8"))
    closed_doc = json.load(open(src("documents/regulation/cfpb_rules_fr/2020-08409.json"), encoding="utf-8"))
    naive_rows = _rows(asset_doc["publication_date"], closed_doc["publication_date"], asset_old, asset_new, closed_old, closed_new, records)
    assert correct_rows != naive_rows
    total = sum(r["fdic_snapshot_rows"] for r in correct_rows)
    assert total == 61786
    assert sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "pre_2020_rules") == 21366
    assert sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "asset_47m_closed_end_25") == 10313
    assert sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "asset_47m_closed_end_100") == 30107
    con = duckdb.connect(DB_PATH, read_only=True)
    db_total = con.execute("SELECT COUNT(*) FROM fact_fdic_financials_quarterly WHERE REPDTE BETWEEN '20190101' AND '20211231'").fetchone()[0]
    con.close()
    assert db_total == total
    answer = {
        "asset_rule_effective_on": asset_switch,
        "closed_end_rule_effective_on": closed_switch,
        "regime_rows": correct_rows,
        "quarter_snapshot_rows_total": total,
        "pre_2020_snapshot_rows": sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "pre_2020_rules"),
        "intermediate_regime_snapshot_rows": sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "asset_47m_closed_end_25"),
        "final_regime_snapshot_rows": sum(r["fdic_snapshot_rows"] for r in correct_rows if r["regime"] == "asset_47m_closed_end_100"),
    }
    fingerprints = {
        "fdic_2019_q1_rows": {"correct": 5428, "naive": None, "tol": 0, "context": "2019 Q1 FDIC rows"},
        "fdic_2020_q2_rows": {"correct": 5131, "naive": None, "tol": 0, "context": "2020 Q2 FDIC rows"},
        "fdic_2020_q3_rows": {"correct": 5098, "naive": None, "tol": 0, "context": "2020 Q3 FDIC rows"},
        "fdic_2021_q4_rows": {"correct": 4904, "naive": None, "tol": 0, "context": "2021 Q4 FDIC rows"},
        "fdic_quarter_rows_total": {"correct": total, "naive": None, "tol": 0, "context": "FDIC snapshot rows"},
        "pre_2020_regime_rows": {"correct": 21366, "naive": None, "tol": 0, "context": "pre-2020 FDIC rows"},
        "asset_47m_closed_end_25_rows": {"correct": 10313, "naive": 5182, "tol": 0, "context": "25-loan FDIC rows"},
        "asset_47m_closed_end_100_rows": {"correct": 30107, "naive": 35402, "tol": 0, "context": "100-loan FDIC rows"},
        "publication_date_100_threshold_rows": {"correct": 30107, "naive": 35402, "tol": 0, "context": "publication-date FDIC rows"},
    }
    assert fingerprints["asset_47m_closed_end_100_rows"]["correct"] != fingerprints["asset_47m_closed_end_100_rows"]["naive"]
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:effective-date regime assignment and independent DuckDB quarter count",
                      "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
