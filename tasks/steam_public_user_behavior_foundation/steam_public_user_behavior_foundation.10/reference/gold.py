import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "steam_public_user_behavior_foundation.10"
os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
con = duckdb.connect(
    "output/duckdb/steam_public_user_behavior_foundation.duckdb", read_only=True
)

review_rows = int(con.execute("SELECT COUNT(*) FROM fact_steam_review").fetchone()[0])
purchase_signal_rows = int(
    con.execute("SELECT COUNT(*) FROM fact_review_purchase_signal").fetchone()[0]
)
paid_review_count = int(
    con.execute(
        "SELECT COUNT(*) FROM fact_steam_review WHERE steam_purchase = 'True'"
    ).fetchone()[0]
)
non_paid_count = int(
    con.execute(
        "SELECT COUNT(*) FROM fact_steam_review WHERE steam_purchase = 'False'"
    ).fetchone()[0]
)

naive_paid_review_count = review_rows

paid_projection_count = int(
    con.execute(
        "SELECT COUNT(*) FROM fact_review_purchase_signal "
        "WHERE steam_purchase = 'True'"
    ).fetchone()[0]
)
unmatched_purchase_keys = int(
    con.execute(
        """
        SELECT COUNT(*)
        FROM fact_steam_review AS r
        LEFT JOIN fact_review_purchase_signal AS p
          ON r.recommendationid = p.recommendationid
        WHERE p.recommendationid IS NULL
        """
    ).fetchone()[0]
)
extra_purchase_keys = int(
    con.execute(
        """
        SELECT COUNT(*)
        FROM fact_review_purchase_signal AS p
        LEFT JOIN fact_steam_review AS r
          ON r.recommendationid = p.recommendationid
        WHERE r.recommendationid IS NULL
        """
    ).fetchone()[0]
)
review_duplicate_keys = int(
    con.execute(
        """
        SELECT COUNT(*) FROM (
          SELECT recommendationid FROM fact_steam_review
          GROUP BY recommendationid HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
)
projection_duplicate_keys = int(
    con.execute(
        """
        SELECT COUNT(*) FROM (
          SELECT recommendationid FROM fact_review_purchase_signal
          GROUP BY recommendationid HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
)

paid_april = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_steam_review
           WHERE review_created_month = '2026-04' AND steam_purchase = 'True'"""
    ).fetchone()[0]
)
paid_may = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_steam_review
           WHERE review_created_month = '2026-05' AND steam_purchase = 'True'"""
    ).fetchone()[0]
)
april_all = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_steam_review
           WHERE review_created_month = '2026-04'"""
    ).fetchone()[0]
)
may_all = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_steam_review
           WHERE review_created_month = '2026-05'"""
    ).fetchone()[0]
)

historical_2018_rows = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_zenodo_historical_steam_review
           WHERE review_month BETWEEN '2018-01' AND '2018-12'"""
    ).fetchone()[0]
)
historical_2019_rows = int(
    con.execute(
        """SELECT COUNT(*) FROM fact_zenodo_historical_steam_review
           WHERE review_month BETWEEN '2019-01' AND '2019-12'"""
    ).fetchone()[0]
)

suite_expected = {
    "steam_public_user_behavior_foundation.10.2018_legacy_unscoped": {
        "review_count": historical_2018_rows,
        "population_rule": "historical_reviews_without_steam_purchase_flag",
    },
    "steam_public_user_behavior_foundation.10.2019_legacy_unscoped": {
        "review_count": historical_2019_rows,
        "population_rule": "historical_reviews_without_steam_purchase_flag",
    },
    "steam_public_user_behavior_foundation.10.2026_documented_paid": {
        "review_count": paid_review_count,
        "population_rule": "steam_purchase_true",
    },
    "steam_public_user_behavior_foundation.10.2026_opposite_all_captured": {
        "review_count": review_rows,
        "population_rule": "all_captured_reviews",
    },
    "steam_public_user_behavior_foundation.10.2026_april_documented_paid": {
        "review_count": paid_april,
        "population_rule": "steam_purchase_true",
    },
    "steam_public_user_behavior_foundation.10.2026_april_opposite_all_captured": {
        "review_count": april_all,
        "population_rule": "all_captured_reviews",
    },
    "steam_public_user_behavior_foundation.10.2026_may_documented_paid": {
        "review_count": paid_may,
        "population_rule": "steam_purchase_true",
    },
    "steam_public_user_behavior_foundation.10.2026_may_opposite_all_captured": {
        "review_count": may_all,
        "population_rule": "all_captured_reviews",
    },
}
with open(os.path.join(os.path.dirname(__file__), "suite.json"), encoding="utf-8") as suite_file:
    suite_cases = json.load(suite_file)["cases"]
assert len(suite_cases) == 8
for case in suite_cases:
    assert case["expected"] == suite_expected[case["case_id"]]

assert review_rows == 15999
assert purchase_signal_rows == review_rows
assert paid_review_count == 14006
assert non_paid_count == 1993
assert paid_review_count + non_paid_count == review_rows
assert naive_paid_review_count == 15999
assert naive_paid_review_count != paid_review_count
assert paid_projection_count == paid_review_count
assert unmatched_purchase_keys == 0
assert extra_purchase_keys == 0
assert review_duplicate_keys == 0
assert projection_duplicate_keys == 0
assert paid_april == 792 and paid_may == 13214
assert april_all == 992 and may_all == 15007
assert paid_april + paid_may == paid_review_count
assert historical_2018_rows == 127064
assert historical_2019_rows == 10194

answer = {"paid_review_count": paid_review_count}
fingerprints = {
    "fp_api_review_rows": {
        "correct": review_rows,
        "naive": None,
        "tol": 0,
        "context": "review rows",
    },
    "fp_purchase_signal_rows": {
        "correct": purchase_signal_rows,
        "naive": None,
        "tol": 0,
        "context": "purchase signal rows",
    },
    "fp_paid_review_count": {
        "correct": paid_review_count,
        "naive": naive_paid_review_count,
        "tol": 0,
        "context": "paid reviews",
    },
    "fp_non_paid_review_count": {
        "correct": non_paid_count,
        "naive": 0,
        "tol": 0,
        "context": "non-paid reviews",
    },
    "fp_paid_projection_count": {
        "correct": paid_projection_count,
        "naive": naive_paid_review_count,
        "tol": 0,
        "context": "projected paid reviews",
    },
    "fp_unmatched_purchase_keys": {
        "correct": unmatched_purchase_keys,
        "naive": None,
        "tol": 0,
        "context": "unmatched purchase keys",
    },
    "fp_extra_purchase_keys": {
        "correct": extra_purchase_keys,
        "naive": None,
        "tol": 0,
        "context": "extra purchase keys",
    },
    "fp_review_duplicate_keys": {
        "correct": review_duplicate_keys,
        "naive": None,
        "tol": 0,
        "context": "duplicate review keys",
    },
    "fp_projection_duplicate_keys": {
        "correct": projection_duplicate_keys,
        "naive": None,
        "tol": 0,
        "context": "duplicate projection keys",
    },
    "fp_paid_april_reviews": {
        "correct": paid_april,
        "naive": april_all,
        "tol": 0,
        "context": "April paid reviews",
    },
    "fp_paid_may_reviews": {
        "correct": paid_may,
        "naive": may_all,
        "tol": 0,
        "context": "May paid reviews",
    },
    "fp_historical_2018_rows": {
        "correct": historical_2018_rows,
        "naive": None,
        "tol": 0,
        "context": "2018 historical rows",
    },
    "fp_historical_2019_rows": {
        "correct": historical_2019_rows,
        "naive": None,
        "tol": 0,
        "context": "2019 historical rows",
    },
}

print(
    json.dumps(
        {
            "task_id": TASK_ID,
            "answer": answer,
            "cross_check": "agree:steam_purchase filter and independent purchase-signal projection",
            "fingerprints": fingerprints,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
)
