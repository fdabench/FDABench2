import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
os.chdir(SCENARIO)
DB = os.path.join(SCENARIO, "output/duckdb/us_automotive_quality_supply_chain.duckdb")
INV_CSV = os.path.join(SCENARIO, "output/datasets/tables/fact_defect_investigation.csv")


def main():
    con = duckdb.connect(DB, read_only=True)
    keyed_rows, linked_rows, linked_campaigns = con.execute(
        """
        SELECT
          COUNT(*) FILTER (WHERE investigation_row_id IS NOT NULL),
          COUNT(*) FILTER (
            WHERE investigation_row_id IS NOT NULL
              AND NULLIF(TRIM(recall_campaign_number), '') IS NOT NULL
          ),
          COUNT(DISTINCT NULLIF(TRIM(recall_campaign_number), '')) FILTER (
            WHERE investigation_row_id IS NOT NULL
              AND NULLIF(TRIM(recall_campaign_number), '') IS NOT NULL
          )
        FROM fact_defect_investigation
        """
    ).fetchone()
    mounted_rows = con.execute("SELECT COUNT(*) FROM fact_defect_investigation").fetchone()[0]
    duplicate_link_rows = linked_rows - linked_campaigns
    con.close()

    assert mounted_rows == 777700
    assert keyed_rows == 154019
    assert linked_rows == 125484
    assert linked_campaigns == 2791
    assert duplicate_link_rows == 122693

    csv_rows = 0
    csv_linked = 0
    csv_campaigns = set()
    with open(INV_CSV, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            csv_rows += 1
            if (row.get("investigation_row_id") or "").strip():
                campaign = (row.get("recall_campaign_number") or "").strip()
                if campaign:
                    csv_linked += 1
                    csv_campaigns.add(campaign)
    assert csv_rows == keyed_rows == 154019
    assert csv_linked == linked_rows == 125484
    assert len(csv_campaigns) == linked_campaigns == 2791

    naive_campaigns = linked_rows
    naive_factor = 1.0
    factor = round(linked_rows / linked_campaigns, 3)
    assert naive_campaigns != linked_campaigns
    assert abs(naive_factor - factor) > 0.001

    answer = {
        "verdict": "overstated",
        "linked_campaigns": linked_campaigns,
        "comparison_factor": factor,
    }
    fingerprints = {
        "mounted_investigation_rows": {
            "correct": mounted_rows,
            "naive": keyed_rows,
            "tol": 0,
            "context": "investigation rows",
        },
        "genuine_investigation_rows": {
            "correct": keyed_rows,
            "naive": mounted_rows,
            "tol": 0,
            "context": "investigation rows",
        },
        "published_cam_pno_link_rows": {
            "correct": linked_rows,
            "naive": None,
            "tol": 0,
            "context": "CAMPNO links",
        },
        "distinct_linked_campaigns": {
            "correct": linked_campaigns,
            "naive": naive_campaigns,
            "tol": 0,
            "context": "campaigns",
        },
        "duplicate_campaign_link_rows": {
            "correct": duplicate_link_rows,
            "naive": 0,
            "tol": 0,
            "context": "duplicate links",
        },
        "published_to_corrected_ratio": {
            "correct": factor,
            "naive": naive_factor,
            "tol": 0.001,
            "context": "ratio",
        },
    }

    answer.update({'distinct_linked_campaigns': int(linked_campaigns)})
    result = {
        "task_id": "us_automotive_quality_supply_chain.17",
        "answer": answer,
        "cross_check": "agree:investigation CSV and keyed DuckDB view",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
