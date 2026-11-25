import csv
import json
from pathlib import Path
import duckdb

from sources import src

DB = src("duckdb/steam_public_user_behavior_foundation.duckdb",
         scenario="steam_public_user_behavior_foundation")
PUBLISHED = Path(__file__).resolve().parents[1] / "inbox/submission/historical_funny_published.csv"
LOWER = 4294967000
UPPER = 4294967295

with open(PUBLISHED, newline="", encoding="utf-8") as fh:
    published_rows = list(csv.DictReader(fh))
assert len(published_rows) == 1
published_total = int(published_rows[0]["published_total"])

con = duckdb.connect(DB, read_only=True)
total_rows, artifact_rows, raw_total, raw_largest = con.execute(f"""
    SELECT count(*),
           count(*) FILTER (WHERE try_cast(funny AS UBIGINT) BETWEEN {LOWER} AND {UPPER}),
           sum(try_cast(funny AS UBIGINT)),
           max(try_cast(funny AS UBIGINT))
    FROM fact_zenodo_historical_steam_review
""").fetchone()
clean_total, cleaned_rows, largest_valid = con.execute(f"""
    SELECT sum(CASE WHEN try_cast(funny AS UBIGINT) BETWEEN {LOWER} AND {UPPER}
                    THEN NULL ELSE try_cast(funny AS UBIGINT) END),
           count(*) FILTER (WHERE NOT (try_cast(funny AS UBIGINT) BETWEEN {LOWER} AND {UPPER})),
           max(try_cast(funny AS UBIGINT)) FILTER (WHERE try_cast(funny AS UBIGINT) < {LOWER})
    FROM fact_zenodo_historical_steam_review
""").fetchone()
assert total_rows == artifact_rows + cleaned_rows

independent_clean_total, independent_artifact_rows = con.execute(f"""
    SELECT (SELECT sum(try_cast(funny AS UBIGINT))
            FROM fact_zenodo_historical_steam_review
            WHERE try_cast(funny AS UBIGINT) < {LOWER}),
           (SELECT count(*)
            FROM fact_zenodo_historical_steam_review
            WHERE try_cast(funny AS UBIGINT) >= {LOWER}
              AND try_cast(funny AS UBIGINT) <= {UPPER})
""").fetchone()
assert independent_clean_total == clean_total
assert independent_artifact_rows == artifact_rows

published_clean_delta = published_total - clean_total

answer = {
    "audit_verdict": "pass" if published_total == clean_total else "fail",
    "clean_funny_total": int(clean_total),
    "published_clean_delta": int(published_clean_delta),
    "affected_review_count": int(artifact_rows),
}
fingerprints = {
    "fp_published_total": {"correct": int(published_total), "naive": None, "tol": 0, "context": "published total"},
    "fp_historical_review_rows": {"correct": int(total_rows), "naive": None, "tol": 0, "context": "historical review rows"},
    "fp_artifact_funny_rows": {"correct": int(artifact_rows), "naive": None, "tol": 0, "context": "artifact rows"},
    "fp_clean_funny_total": {"correct": int(clean_total), "naive": int(raw_total), "tol": 0, "context": "clean funny votes"},
    "fp_clean_funny_rows": {"correct": int(cleaned_rows), "naive": int(total_rows), "tol": 0, "context": "cleaned rows"},
    "fp_largest_valid_funny": {"correct": int(largest_valid), "naive": int(raw_largest), "tol": 0, "context": "largest valid funny count"},
    "fp_published_clean_delta": {"correct": int(published_clean_delta), "naive": None, "tol": 0, "context": "vote delta"},
}
print(json.dumps({"task_id": "steam_public_user_behavior_foundation.20", "answer": answer, "cross_check": "agree:conditional-null cleaning and independent valid-range subquery", "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
