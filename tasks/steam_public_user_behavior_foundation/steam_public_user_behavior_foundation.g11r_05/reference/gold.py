import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import glob
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
RAW = "output/datasets/steam_reviews_api/raw/*.json"

paths = sorted(glob.glob(RAW))
assert paths
total_reviews = 0
hardware_rows = 0
deck_rows = 0
identifier_rows = 0
flag_rows = 0
for path in paths:
    with open(path, encoding="utf-8") as fh:
        payload = json.load(fh)
    for review in payload.get("reviews", []):
        total_reviews += 1
        hardware_rows += int("hardware" in review)
        deck_rows += int("deck_playtime_at_review" in (review.get("author") or {}))
        identifier_rows += int(bool(review.get("recommendationid")))
        flag_rows += int(all(k in review for k in ("voted_up", "steam_purchase", "received_for_free")))

con = duckdb.connect(DB, read_only=True)
db_reviews = con.execute("SELECT COUNT(*) FROM fact_steam_review").fetchone()[0]
db_ids = con.execute("SELECT COUNT(*) FROM fact_steam_review WHERE recommendationid IS NOT NULL").fetchone()[0]
assert total_reviews == 15999
assert db_reviews == total_reviews
assert identifier_rows == db_ids == total_reviews
assert flag_rows == total_reviews

naive_hardware_rows = total_reviews
naive_deck_rows = total_reviews
assert hardware_rows != naive_hardware_rows
assert deck_rows != naive_deck_rows

hardware_rate = round(hardware_rows / total_reviews * 100.0, 2)
deck_rate = round(deck_rows / total_reviews * 100.0, 2)
naive_hardware_rate = round(naive_hardware_rows / total_reviews * 100.0, 2)
naive_deck_rate = round(naive_deck_rows / total_reviews * 100.0, 2)
assert hardware_rate == 11.43
assert deck_rate == 2.44
assert hardware_rate != naive_hardware_rate
assert deck_rate != naive_deck_rate

answer = {
    "patched_path": "submission/reviews_transform_fixed.py",
    "optional_hardware_rate": hardware_rate,
    "optional_deck_rate": deck_rate,
}
fingerprints = {
    "fp_review_rows": {
        "correct": int(total_reviews), "naive": None, "tol": 0,
        "context": "review rows",
    },
    "fp_hardware_supplied_rows": {
        "correct": int(hardware_rows), "naive": int(naive_hardware_rows), "tol": 0,
        "context": "hardware rows",
    },
    "fp_deck_supplied_rows": {
        "correct": int(deck_rows), "naive": int(naive_deck_rows), "tol": 0,
        "context": "deck rows",
    },
    "fp_hardware_omitted_rows": {
        "correct": int(total_reviews - hardware_rows), "naive": int(total_reviews - naive_hardware_rows), "tol": 0,
        "context": "hardware omitted rows",
    },
    "fp_deck_omitted_rows": {
        "correct": int(total_reviews - deck_rows), "naive": int(total_reviews - naive_deck_rows), "tol": 0,
        "context": "deck omitted rows",
    },
    "fp_hardware_rate_percent": {
        "correct": hardware_rate, "naive": naive_hardware_rate, "tol": 0.005,
        "context": "hardware percent",
    },
    "fp_deck_rate_percent": {
        "correct": deck_rate, "naive": naive_deck_rate, "tol": 0.005,
        "context": "deck percent",
    },
    "fp_identifier_preservation_rows": {
        "correct": int(identifier_rows), "naive": None, "tol": 0,
        "context": "identifier rows",
    },
    "fp_flag_preservation_rows": {
        "correct": int(flag_rows), "naive": None, "tol": 0,
        "context": "review flag rows",
    },
}

assert fingerprints["fp_hardware_supplied_rows"]["correct"] > 1000
assert fingerprints["fp_deck_supplied_rows"]["correct"] > 100
print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.g11r_05",
    "answer": answer,
    "cross_check": "agree:raw review capture and fact_steam_review row/identifier counts",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
