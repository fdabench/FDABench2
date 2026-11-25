import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
con = duckdb.connect("output/duckdb/us_aviation_ops.duckdb", read_only=True)
table = "dim_aircraft_model"

model_count = int(con.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
distinct_model_count = int(
    con.execute(f"SELECT count(DISTINCT mfr_mdl_code) FROM {table}").fetchone()[0]
)
assert model_count == distinct_model_count
assert model_count == 93874

models_without_published_speed = int(
    con.execute(
        f"SELECT count(*) FROM {table} WHERE cruising_speed_mph = 0"
    ).fetchone()[0]
)
usable_model_count = int(
    con.execute(
        f"SELECT count(*) FROM {table} WHERE cruising_speed_mph > 0"
    ).fetchone()[0]
)
assert models_without_published_speed + usable_model_count == model_count
assert models_without_published_speed == 80100
assert usable_model_count == 13774

usable_mean_raw = float(
    con.execute(
        f"SELECT avg(cruising_speed_mph) FROM {table} WHERE cruising_speed_mph > 0"
    ).fetchone()[0]
)
usable_speed_mean = round(usable_mean_raw, 2)
assert usable_speed_mean == 100.92

usable_sum = int(
    con.execute(
        f"SELECT sum(cruising_speed_mph) FROM {table} WHERE cruising_speed_mph > 0"
    ).fetchone()[0]
)
usable_mean_cross = round(usable_sum / usable_model_count, 2)
assert usable_mean_cross == usable_speed_mean
assert usable_sum == 1390016

naive_mean_raw = float(
    con.execute(f"SELECT avg(cruising_speed_mph) FROM {table}").fetchone()[0]
)
naive_mean = round(naive_mean_raw, 2)
assert naive_mean == 14.81
assert naive_mean != usable_speed_mean

naive_models_without_published_speed = int(
    con.execute(
        f"SELECT count(*) FROM {table} WHERE cruising_speed_mph IS NULL"
    ).fetchone()[0]
)
naive_usable_model_count = int(
    con.execute(
        f"SELECT count(*) FROM {table} WHERE cruising_speed_mph IS NOT NULL"
    ).fetchone()[0]
)
assert naive_models_without_published_speed == 0
assert naive_models_without_published_speed != models_without_published_speed
assert naive_usable_model_count == model_count

sentinel_share = round(100.0 * models_without_published_speed / model_count, 4)
assert sentinel_share == 85.3271
naive_sentinel_share = round(
    100.0 * naive_models_without_published_speed / model_count, 4
)
assert naive_sentinel_share != sentinel_share

finding = {
    "defect_kind": "numeric_sentinel",
    "location": "dim_aircraft_model.cruising_speed_mph",
    "magnitude": {
        "sentinel_value_mph": 0,
        "affected_models": models_without_published_speed,
        "total_models": model_count,
        "share_percent": sentinel_share,
        "naive_mean_mph": naive_mean,
        "corrected_mean_mph": usable_speed_mean,
    },
}

answer = {
    "model_count": model_count,
    "models_without_published_speed": models_without_published_speed,
    "usable_speed_mean": usable_speed_mean,
}

fingerprints = {
    "model_rows": {
        "correct": model_count,
        "naive": None,
        "tol": 0,
        "context": "model rows",
    },
    "sentinel_models": {
        "correct": models_without_published_speed,
        "naive": naive_models_without_published_speed,
        "tol": 0,
        "context": "sentinel models",
    },
    "usable_models": {
        "correct": usable_model_count,
        "naive": naive_usable_model_count,
        "tol": 0,
        "context": "usable models",
    },
    "usable_speed_sum_mph": {
        "correct": usable_sum,
        "naive": None,
        "tol": 0,
        "context": "mph sum",
    },
    "usable_speed_mean_mph": {
        "correct": usable_speed_mean,
        "naive": naive_mean,
        "tol": 0.01,
        "context": "speed mph",
    },
    "sentinel_share_percent": {
        "correct": sentinel_share,
        "naive": naive_sentinel_share,
        "tol": 0.0001,
        "context": "percent",
    },
}

print(
    json.dumps(
        {
            "task_id": "us_aviation_ops.08",
            "answer": answer,
            "cross_check": "agree:positive-speed-avg-and-sum-count",
            "fingerprints": fingerprints,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
)
