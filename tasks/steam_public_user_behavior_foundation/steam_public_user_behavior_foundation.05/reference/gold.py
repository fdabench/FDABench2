import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/steam_public_user_behavior_foundation")
DB = "output/duckdb/steam_public_user_behavior_foundation.duckdb"
con = duckdb.connect(DB, read_only=True)

os_rows = con.execute("""
    SELECT percentage, percentage_point_change, extracted_month
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version'
    ORDER BY TRY_CAST(item_rank AS INTEGER), item_name
""").fetchall()
assert len(os_rows) == 21
months = sorted({r[2] for r in os_rows})
assert months == ["2026-05"]
assert all(isinstance(r[0], str) and r[0].endswith("%") for r in os_rows)
assert all(isinstance(r[1], str) and r[1].endswith("%") for r in os_rows)

parsed_percentages = [float(r[0][:-1]) for r in os_rows]
parsed_changes = [float(r[1][:-1]) for r in os_rows]
os_percentage_sum = round(sum(parsed_percentages), 2)
change_point_sum = round(sum(parsed_changes), 2)
assert os_percentage_sum == 95.99

naive_cast_success_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version'
      AND TRY_CAST(percentage AS DOUBLE) IS NOT NULL
""").fetchone()[0]
naive_sum = con.execute("""
    SELECT SUM(TRY_CAST(percentage AS DOUBLE))
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version'
""").fetchone()[0]
assert naive_cast_success_rows == 0
assert naive_sum is None
assert naive_cast_success_rows != len(os_rows)
assert naive_sum is None or abs(float(naive_sum) - os_percentage_sum) > 1e-9

sql_sum = con.execute("""
    SELECT ROUND(SUM(CAST(REPLACE(percentage, '%', '') AS DOUBLE)), 2)
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version'
""").fetchone()[0]
sql_change_sum = con.execute("""
    SELECT ROUND(SUM(CAST(REPLACE(percentage_point_change, '%', '') AS DOUBLE)), 2)
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version'
""").fetchone()[0]
assert float(sql_sum) == os_percentage_sum
assert float(sql_change_sum) == change_point_sum

all_hardware_rows = con.execute("SELECT COUNT(*) FROM fact_hardware_survey_item").fetchone()[0]
assert all_hardware_rows == 376
month_rows = con.execute("""
    SELECT COUNT(*)
    FROM fact_hardware_survey_item
    WHERE survey_category = 'OS Version' AND extracted_month = '2026-05'
""").fetchone()[0]
assert month_rows == len(os_rows)

answer = {
    "observation_month": months[0],
    "os_percentage_sum": os_percentage_sum,
}
fingerprints = {
    "fp_hardware_rows": {
        "correct": int(all_hardware_rows), "naive": None, "tol": 0,
        "context": "hardware rows"
    },
    "fp_os_rows": {
        "correct": int(len(os_rows)), "naive": None, "tol": 0,
        "context": "OS rows"
    },
    "fp_percentage_parse_success": {
        "correct": int(len(parsed_percentages)), "naive": int(naive_cast_success_rows), "tol": 0,
        "context": "OS percentage rows"
    },
    "fp_os_percentage_sum": {
        "correct": float(os_percentage_sum), "naive": None, "tol": 0.005,
        "context": "percentage points"
    },
    "fp_change_parse_success": {
        "correct": int(len(parsed_changes)), "naive": 0, "tol": 0,
        "context": "percentage-point changes"
    },
    "fp_os_month_rows": {
        "correct": int(month_rows), "naive": None, "tol": 0,
        "context": "OS month rows"
    }
}

print(json.dumps({
    "task_id": "steam_public_user_behavior_foundation.05",
    "answer": answer,
    "cross_check": "agree:Python suffix parsing and independent SQL REPLACE parsing; one-month row reconciliation",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
