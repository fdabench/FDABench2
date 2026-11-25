import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb

SCENARIO = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(SCENARIO, "output/duckdb/us_automotive_quality_supply_chain.duckdb")
os.chdir(SCENARIO)
con = duckdb.connect(DB_PATH, read_only=True)

metric_sql = """
SELECT COUNT(*) AS bridge_rows,
       COUNT(*) FILTER (WHERE lower(trim(match_strength)) = 'weak') AS weak_links,
       COUNT(*) FILTER (WHERE lower(trim(value_disagreement_flag)) = 'true') AS value_disagreements,
       COUNT(DISTINCT nhtsa_campaign_number) AS us_campaigns_linked
FROM bridge_recall_crossjurisdiction
"""
bridge_rows, weak_links, value_disagreements, us_campaigns_linked = con.execute(metric_sql).fetchone()
bridge_rows, weak_links = int(bridge_rows), int(weak_links)
value_disagreements, us_campaigns_linked = int(value_disagreements), int(us_campaigns_linked)
assert bridge_rows == 1813
assert weak_links == 1803
assert value_disagreements == 1787
assert us_campaigns_linked == 58

rows = con.execute(
    "SELECT match_strength, value_disagreement_flag, nhtsa_campaign_number "
    "FROM bridge_recall_crossjurisdiction ORDER BY crossjur_id, match_key"
).fetchall()
py_metrics = (
    len(rows),
    sum(1 for s, _, _ in rows if str(s).strip().lower() == "weak"),
    sum(1 for _, f, _ in rows if str(f).strip().lower() == "true"),
    len({c for _, _, c in rows if c is not None}),
)
assert py_metrics == (bridge_rows, weak_links, value_disagreements, us_campaigns_linked)

us_units, canada_units = con.execute(
    "SELECT SUM(try_cast(nhtsa_units AS BIGINT)), SUM(try_cast(tc_units AS BIGINT)) "
    "FROM bridge_recall_crossjurisdiction"
).fetchone()
us_units, canada_units = int(us_units), int(canada_units)
naive_combined_units = us_units + canada_units
assert us_units == 833752767
assert canada_units == 3819185200
assert naive_combined_units == 4652937967

additive_ok = bool(weak_links == 0 and value_disagreements == 0)
naive_additive_ok = True
assert additive_ok is False
assert naive_additive_ok != additive_ok

answer = {
    "linkage_rows": bridge_rows,
    "links_requiring_review": weak_links,
    "value_disagreements": value_disagreements,
    "us_campaigns_linked": us_campaigns_linked,
    "additive_ok": additive_ok,
}
cross_check = "agree:linkage counts via independent row aggregation; separate US/Canada unit sums"
fingerprints = {
    "linkage_rows": {"correct": bridge_rows, "naive": None, "tol": 0, "context": "links"},
    "links_requiring_review": {"correct": weak_links, "naive": None, "tol": 0, "context": "links"},
    "value_disagreements": {"correct": value_disagreements, "naive": None, "tol": 0, "context": "links"},
    "us_campaigns_linked": {"correct": us_campaigns_linked, "naive": None, "tol": 0, "context": "campaigns"},
    "us_units": {"correct": us_units, "naive": naive_combined_units, "tol": 0, "context": "units"},
}
assert fingerprints["us_units"]["correct"] != fingerprints["us_units"]["naive"]
print(json.dumps({"task_id": "us_automotive_quality_supply_chain.06", "answer": answer,
                  "cross_check": cross_check, "fingerprints": fingerprints}, separators=(",", ":")))
