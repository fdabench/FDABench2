#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "terminal_search_ad_recommendation.03"
os.chdir(f"{_DATA_ROOT}/terminal_search_ad_recommendation")
con = duckdb.connect("output/duckdb/terminal_search_ad_recommendation.duckdb", read_only=True)
table = "content_interaction_mind_news_rec"

labels = [r[0] for r in con.execute(
    f"SELECT DISTINCT hour FROM {table} WHERE hour IS NOT NULL ORDER BY hour"
).fetchall()]
distinct_time_labels = len(labels)
article_time_coverage_rows = int(con.execute(
    f"SELECT COUNT(*) FROM {table} WHERE title IS NOT NULL AND hour IS NULL"
).fetchone()[0])
time_label_examples = labels[:4]

impression_rows = int(con.execute(
    f"SELECT COUNT(*) FROM {table} WHERE imp_id IS NOT NULL AND click IS NOT NULL"
).fetchone()[0])
article_rows_by_key = int(con.execute(
    f"SELECT COUNT(*) FROM {table} WHERE imp_id IS NULL AND news_id IS NOT NULL"
).fetchone()[0])
relation_rows = int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

naive_article_time_coverage_rows = int(con.execute(
    f"SELECT COUNT(*) FROM {table} WHERE title IS NOT NULL AND hour IS NOT NULL"
).fetchone()[0])
naive_numeric_labels = int(con.execute(
    f"SELECT COUNT(DISTINCT regexp_replace(hour, '(AM|PM)$', '')) FROM {table} WHERE hour IS NOT NULL"
).fetchone()[0])
assert naive_article_time_coverage_rows == 0
assert naive_article_time_coverage_rows != article_time_coverage_rows
assert naive_numeric_labels != distinct_time_labels

answer = {
    'impression_rows_with_time': int(con.execute(f"SELECT COUNT(*) FROM {table} WHERE click IS NOT NULL AND hour IS NOT NULL").fetchone()[0]),
    "distinct_time_labels": distinct_time_labels,
    "article_time_coverage_rows": article_time_coverage_rows,
    "time_label_examples": time_label_examples,
}
fingerprints = {
    "relation_rows": {"correct": relation_rows, "naive": None, "tol": 0, "context": "relation rows"},
    "impression_rows": {"correct": impression_rows, "naive": None, "tol": 0, "context": "impression rows"},
    "article_time_coverage_rows": {"correct": article_time_coverage_rows, "naive": naive_article_time_coverage_rows, "tol": 0, "context": "article rows"},
    "distinct_time_labels": {"correct": distinct_time_labels, "naive": naive_numeric_labels, "tol": 0, "context": "time labels"},
    "am_pm_label_pairs": {"correct": naive_numeric_labels, "naive": None, "tol": 0, "context": "AM/PM label pairs"},
}
print(json.dumps({"task_id": TASK_ID, "answer": answer,
                  "cross_check": "agree:signature-partition-and-independent-label-domain",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
