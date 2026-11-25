import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_automotive_quality_supply_chain.10"
os.chdir(f"{_DATA_ROOT}/us_automotive_quality_supply_chain")
con = duckdb.connect("output/duckdb/us_automotive_quality_supply_chain.duckdb", read_only=True)

all_rows, source_rows, null_id_rows, source_ids = con.execute("""
    SELECT
      COUNT(*) FILTER (WHERE TRUE),
      COUNT(*) FILTER (WHERE source_file LIKE '%FLAT_INV.txt'),
      COUNT(*) FILTER (WHERE source_file LIKE '%FLAT_INV.txt' AND investigation_row_id IS NULL),
      COUNT(DISTINCT investigation_row_id) FILTER (WHERE source_file LIKE '%FLAT_INV.txt')
    FROM fact_defect_investigation
""").fetchone()

linked_rows, distinct_campaigns, null_campaign_rows = con.execute("""
    SELECT
      COUNT(*) FILTER (
        WHERE source_file LIKE '%FLAT_INV.txt'
          AND NULLIF(trim(recall_campaign_number), '') IS NOT NULL
      ),
      COUNT(DISTINCT NULLIF(trim(recall_campaign_number), '')) FILTER (
        WHERE source_file LIKE '%FLAT_INV.txt'
      ),
      COUNT(*) FILTER (
        WHERE source_file LIKE '%FLAT_INV.txt'
          AND NULLIF(trim(recall_campaign_number), '') IS NULL
      )
    FROM fact_defect_investigation
""").fetchone()

duplicate_campaign_rows = linked_rows - distinct_campaigns
unrelated_rows_removed = all_rows - source_rows

csv_rows, csv_ids, csv_campaigns = con.execute("""
    SELECT COUNT(*), COUNT(DISTINCT investigation_row_id),
           COUNT(DISTINCT NULLIF(trim(recall_campaign_number), ''))
    FROM read_csv_auto('output/datasets/tables/fact_defect_investigation.csv',
                       header=true, all_varchar=true)
    WHERE source_file LIKE '%FLAT_INV.txt'
""").fetchone()

assert all_rows == 777700
assert source_rows == 154019
assert null_id_rows == 0
assert source_ids == 154019
assert linked_rows == 125484
assert distinct_campaigns == 2791
assert null_campaign_rows == 28535
assert duplicate_campaign_rows == 122693
assert unrelated_rows_removed == 623681
assert (csv_rows, csv_ids, csv_campaigns) == (source_rows, source_ids, distinct_campaigns)

naive_source_rows = all_rows
naive_campaign_links = linked_rows
assert naive_source_rows != source_rows
assert naive_campaign_links != distinct_campaigns

answer = {
    "patched": bool(
        source_rows == source_ids
        and null_id_rows == 0
        and distinct_campaigns < linked_rows
        and duplicate_campaign_rows > 0
        and unrelated_rows_removed > 0
    ),
    "distinct_campaigns": int(distinct_campaigns),
    "campaign_coverage_gap_rows": int(null_campaign_rows),
    "campaign_record_adjustment": int(duplicate_campaign_rows),
}
fingerprints = {
    "investigation_union_rows": {
        "correct": int(source_rows), "naive": int(naive_source_rows), "tol": 0,
        "context": "investigation rows"
    },
    "investigation_source_ids": {
        "correct": int(source_ids), "naive": None, "tol": 0,
        "context": "investigation IDs"
    },
    "campaign_link_rows": {
        "correct": int(linked_rows), "naive": None, "tol": 0,
        "context": "campaign link rows"
    },
    "distinct_campaign_ids": {
        "correct": int(distinct_campaigns), "naive": int(naive_campaign_links), "tol": 0,
        "context": "campaigns"
    },
    "campaign_record_adjustment": {
        "correct": int(duplicate_campaign_rows), "naive": 0, "tol": 0,
        "context": "duplicate campaign rows"
    },
    "unrelated_rows_removed": {
        "correct": int(unrelated_rows_removed), "naive": 0, "tol": 0,
        "context": "rows removed"
    },
    "campaign_coverage_gap_rows": {
        "correct": int(null_campaign_rows), "naive": 0, "tol": 0,
        "context": "blank campaign rows"
    }
}
assert fingerprints["investigation_union_rows"]["correct"] != fingerprints["investigation_union_rows"]["naive"]
assert fingerprints["distinct_campaign_ids"]["correct"] != fingerprints["distinct_campaign_ids"]["naive"]
assert fingerprints["campaign_record_adjustment"]["correct"] != fingerprints["campaign_record_adjustment"]["naive"]
assert fingerprints["unrelated_rows_removed"]["correct"] != fingerprints["unrelated_rows_removed"]["naive"]
assert fingerprints["campaign_coverage_gap_rows"]["correct"] != fingerprints["campaign_coverage_gap_rows"]["naive"]

print(json.dumps({
    "task_id": TASK_ID,
    "answer": answer,
    "cross_check": "agree:source-file filtered mounted table and CSV-backed investigation population",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
