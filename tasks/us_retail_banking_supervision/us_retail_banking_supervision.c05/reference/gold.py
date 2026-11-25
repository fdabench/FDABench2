import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import hashlib
import json
import os
import re
import sys

import duckdb

TASK_ID = "us_retail_banking_supervision.c05"
os.chdir(f"{_DATA_ROOT}/us_retail_banking_supervision")
os.environ.setdefault("DATA_SPACE", "us_retail_banking_supervision")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "_shared"))
from sources import src


def main():
    notice = json.load(open(src("documents/regulation/cfpb_rules_fr/2019-27522.json"), encoding="utf-8"))
    abstract = notice.get("abstract", "")
    m = re.search(r"assets of \$(\d+) million or less", abstract, re.I)
    assert m and notice.get("effective_on") == "2020-01-01", "operative threshold clause missing"
    threshold_millions = int(m.group(1))
    threshold_usd = threshold_millions * 1_000_000
    threshold_asset_units = threshold_usd // 1_000
    assert threshold_asset_units == 47_000

    xml_path = src("documents/regulation/ecfr_12cfr/title-12_part-1002_eff-2024-08-02.xml")
    xml_bytes = open(xml_path, "rb").read()
    assert hashlib.sha256(xml_bytes).hexdigest() == "742e163673c7f74551d60d51b457eb84ae0334c91c209841524e891ab17b49a4"
    xml_text = xml_bytes.decode("utf-8", errors="replace")
    assert "PART 1002" in xml_text and "REGULATION B" in xml_text

    csv_path = src("datasets/bank_financials/tables/fact_fdic_financials_quarterly.csv")
    selected = []
    with open(csv_path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("REPDTE") != "20200331":
                continue
            asset = float(row["ASSET"])
            if asset <= threshold_asset_units:
                selected.append(row)
    assert len(selected) == 401
    assert all(r.get("DEP") not in (None, "") for r in selected)
    eligible_institutions = len(selected)
    eligible_deposits_thousands = sum(float(r["DEP"]) for r in selected)
    eligible_deposits_usd = int(round(eligible_deposits_thousands * 1_000))
    assert eligible_deposits_thousands == 9_233_301.0
    assert eligible_deposits_usd == 9_233_301_000
    duplicate_certs = len(selected) - len({r["CERT"] for r in selected})
    assert duplicate_certs == 0

    db = duckdb.connect(
        f"{_DATA_ROOT}/us_retail_banking_supervision/output/duckdb/us_retail_banking_supervision.duckdb",
        read_only=True,
    )
    db_n, db_dep = db.execute(
        """select count(*)::BIGINT, sum(try_cast(DEP as DOUBLE))
           from fact_fdic_financials_quarterly
           where REPDTE='20200331' and try_cast(ASSET as DOUBLE) <= ?""",
        [threshold_asset_units],
    ).fetchone()
    naive_n, naive_dep = db.execute(
        """select count(*)::BIGINT, sum(try_cast(DEP as DOUBLE))
           from fact_fdic_financials_quarterly
           where REPDTE='20200331' and try_cast(ASSET as DOUBLE) <= ?""",
        [threshold_usd],
    ).fetchone()
    db.close()
    assert int(db_n) == eligible_institutions and float(db_dep) == eligible_deposits_thousands
    assert int(naive_n) == 5_133 and float(naive_dep) == 4_041_508_160.0
    assert int(naive_n) != eligible_institutions
    assert float(naive_dep) != eligible_deposits_thousands

    answer = {
        "threshold_effective_on": notice["effective_on"],
        "threshold_asset_units": threshold_asset_units,
        "eligible_institutions": eligible_institutions,
        "eligible_deposits_fdic_thousands": eligible_deposits_thousands,
        "eligible_deposits_usd": eligible_deposits_usd,
        "eligible_cert_duplicates": duplicate_certs,
    }
    fingerprints = {
        "threshold_asset_units": {"correct": threshold_asset_units, "naive": threshold_usd, "tol": 0, "context": "asset units"},
        "eligible_institutions": {"correct": eligible_institutions, "naive": int(naive_n), "tol": 0, "context": "eligible institutions"},
        "eligible_deposits_thousands": {"correct": eligible_deposits_thousands, "naive": float(naive_dep), "tol": 0.5, "context": "deposits thousands"},
        "eligible_deposits_usd": {"correct": eligible_deposits_usd, "naive": int(round(float(naive_dep) * 1_000)), "tol": 0.5, "context": "deposits USD"},
        "eligible_cert_duplicates": {"correct": duplicate_certs, "naive": None, "tol": 0, "context": "duplicate CERT rows"},
    }
    assert abs(fingerprints["eligible_deposits_usd"]["correct"] - fingerprints["eligible_deposits_usd"]["naive"]) > fingerprints["eligible_deposits_usd"]["tol"]
    print(json.dumps({"task_id": TASK_ID, "answer": answer,
                      "cross_check": "agree:Federal Register threshold + CSV aggregate + DuckDB aggregate; eCFR snapshot verified",
                      "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
