import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/ofac_sanctions")
DB = "output/duckdb/ofac_sanctions.duckdb"
con = duckdb.connect(DB, read_only=True)

candidate_rows = con.execute("SELECT count(*) FROM bridge_crosslist_entity").fetchone()[0]
ofac_flagged_rows = con.execute("SELECT count(*) FROM bridge_crosslist_entity WHERE on_ofac_sdn='true'").fetchone()[0]
exact_rows = con.execute("SELECT count(*) FROM bridge_crosslist_entity WHERE match_strength='exact'").fetchone()[0]
unmatched_rows = con.execute("SELECT count(*) FROM bridge_crosslist_entity WHERE on_ofac_sdn='false'").fetchone()[0]
duplicate_crosslist_id_rows = con.execute("""
    SELECT count(*) - count(DISTINCT crosslist_id) FROM bridge_crosslist_entity
""").fetchone()[0]
eu_flagged_rows = con.execute("""
    SELECT count(*) FROM bridge_crosslist_entity
    WHERE "list"='eu' AND on_ofac_sdn='true'
""").fetchone()[0]
eu_candidate_rows = con.execute("""
    SELECT count(*) FROM bridge_crosslist_entity WHERE "list"='eu'
""").fetchone()[0]

rows = con.execute("""
WITH grouped AS (
  SELECT "list" AS authority, match_strength,
         on_ofac_sdn AS confirmation_flag, count(*) AS n
  FROM bridge_crosslist_entity
  GROUP BY 1,2,3
), totals AS (
  SELECT "list" AS authority, count(*) AS total
  FROM bridge_crosslist_entity GROUP BY 1
)
SELECT g.authority, g.match_strength, g.confirmation_flag, g.n,
       round(100.0 * g.n / t.total, 2) AS pct
FROM grouped g JOIN totals t USING (authority)
ORDER BY CASE g.authority WHEN 'eu' THEN 1 WHEN 'uk' THEN 2 WHEN 'un' THEN 3 ELSE 9 END,
         CASE g.match_strength WHEN 'moderate' THEN 1 WHEN 'n/a' THEN 2 ELSE 9 END,
         g.confirmation_flag DESC
""").fetchall()
by_authority = [
    {"authority": a, "match_strength": ms, "confirmation_flag": (flag == "true"),
     "rows": int(n), "pct_of_authority": float(pct)}
    for a, ms, flag, n, pct in rows
]

raw = con.execute("SELECT \"list\", match_strength, on_ofac_sdn FROM bridge_crosslist_entity").fetchall()
assert len(raw) == candidate_rows == 45548
assert sum(flag == "true" for _, _, flag in raw) == ofac_flagged_rows == 1880
assert sum(flag == "false" for _, _, flag in raw) == unmatched_rows == 43668
assert exact_rows == 0
assert duplicate_crosslist_id_rows == 8310
assert eu_flagged_rows == 759
py_groups = {}
py_totals = {}
for authority, strength, flag in raw:
    py_groups[(authority, strength, flag)] = py_groups.get((authority, strength, flag), 0) + 1
    py_totals[authority] = py_totals.get(authority, 0) + 1
assert [(x[0], x[1], x[2], x[3]) for x in rows] == sorted(
    [(a, ms, f, n) for (a, ms, f), n in py_groups.items()],
    key=lambda x: ({"eu": 1, "uk": 2, "un": 3}.get(x[0], 9), {"moderate": 1, "n/a": 2}.get(x[1], 9), -int(x[2] == "true"))
)
for item in by_authority:
    raw_n = py_groups[(item["authority"], item["match_strength"], "true" if item["confirmation_flag"] else "false")]
    py_pct = round(100.0 * raw_n / py_totals[item["authority"]], 2)
    assert item["rows"] == raw_n and item["pct_of_authority"] == py_pct

naive_flagged_rows = candidate_rows
naive_unmatched_rows = 0
naive_eu_flagged_rows = eu_candidate_rows
assert naive_flagged_rows != ofac_flagged_rows
assert naive_unmatched_rows != unmatched_rows
assert naive_eu_flagged_rows != eu_flagged_rows

answer = {
    "candidate_rows": int(candidate_rows),
    "ofac_flagged_rows": int(ofac_flagged_rows),
    "exact_rows": int(exact_rows),
    "unmatched_rows": int(unmatched_rows),
    "by_authority": by_authority,
}
fingerprints = {
    "candidate_bridge_rows": {"correct": int(candidate_rows), "naive": None, "tol": 0, "context": "bridge rows"},
    "flagged_confirmation_rows": {"correct": int(ofac_flagged_rows), "naive": int(naive_flagged_rows), "tol": 0, "context": "confirmed rows"},
    "unmatched_denominator_rows": {"correct": int(unmatched_rows), "naive": int(naive_unmatched_rows), "tol": 0, "context": "unmatched rows"},
    "exact_strength_rows": {"correct": int(exact_rows), "naive": int(ofac_flagged_rows), "tol": 0, "context": "exact matches"},
    "duplicate_crosslist_id_rows": {"correct": int(duplicate_crosslist_id_rows), "naive": None, "tol": 0, "context": "duplicate rows"},
    "eu_flagged_rows": {"correct": int(eu_flagged_rows), "naive": int(naive_eu_flagged_rows), "tol": 0, "context": "EU rows"},
}
print(json.dumps({"task_id": "ofac_sanctions.06", "answer": answer,
                  "cross_check": "agree:bridge-row and Python aggregation",
                  "fingerprints": fingerprints}, separators=(",", ":")))
