import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import duckdb


TASK_ID = "us_automotive_quality_supply_chain.19"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_automotive_quality_supply_chain.duckdb")


def round3(value):
    return float(Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(database=DB_PATH, read_only=True)

    source_rows = con.execute("SELECT COUNT(*) FROM fact_fuel_economy_vehicle").fetchone()[0]
    blended_where = "lower(trim(phev_blended)) = 'true'"
    blended_count = con.execute(
        f"SELECT COUNT(*) FROM fact_fuel_economy_vehicle WHERE {blended_where}"
    ).fetchone()[0]
    range_sum = con.execute(
        f"""SELECT COALESCE(SUM(TRY_CAST(range_miles AS DOUBLE)), 0)
             FROM fact_fuel_economy_vehicle
             WHERE {blended_where} AND TRY_CAST(range_miles AS DOUBLE) > 0"""
    ).fetchone()[0]
    range_available_rows = con.execute(
        f"""SELECT COUNT(*) FROM fact_fuel_economy_vehicle
             WHERE {blended_where} AND TRY_CAST(range_miles AS DOUBLE) > 0"""
    ).fetchone()[0]
    ghg_available_rows = con.execute(
        f"""SELECT COUNT(*) FROM fact_fuel_economy_vehicle
             WHERE {blended_where} AND TRY_CAST(greenhouse_gas_score AS DOUBLE) >= 0"""
    ).fetchone()[0]
    ghg_sum = con.execute(
        f"""SELECT COALESCE(SUM(TRY_CAST(greenhouse_gas_score AS DOUBLE)), 0)
             FROM fact_fuel_economy_vehicle
             WHERE {blended_where} AND TRY_CAST(greenhouse_gas_score AS DOUBLE) >= 0"""
    ).fetchone()[0]
    average_range = round3(range_sum / range_available_rows)
    average_ghg_score = round3(ghg_sum / ghg_available_rows)

    text_heuristic = """lower(coalesce(fuel_type, '') || ' ' || coalesce(fuel_type_1, '') || ' ' || coalesce(fuel_type_2, '')) LIKE '%electric%'
                    OR lower(coalesce(fuel_type, '') || ' ' || coalesce(fuel_type_1, '') || ' ' || coalesce(fuel_type_2, '')) LIKE '%plug-in%'"""
    naive_text_count, naive_text_range_sum, naive_text_ghg_rows, naive_text_ghg_sum, naive_text_ghg_all_sum = con.execute(
        f"""SELECT COUNT(*), COALESCE(SUM(TRY_CAST(range_miles AS DOUBLE)), 0),
                    COUNT(*) FILTER (WHERE TRY_CAST(greenhouse_gas_score AS DOUBLE) >= 0),
                    COALESCE(SUM(TRY_CAST(greenhouse_gas_score AS DOUBLE)) FILTER (WHERE TRY_CAST(greenhouse_gas_score AS DOUBLE) >= 0), 0),
                    COALESCE(SUM(TRY_CAST(greenhouse_gas_score AS DOUBLE)), 0)
             FROM fact_fuel_economy_vehicle WHERE {text_heuristic}"""
    ).fetchone()
    naive_text_range_mean = naive_text_range_sum / naive_text_count
    naive_text_ghg_mean = naive_text_ghg_sum / naive_text_ghg_rows
    naive_text_ghg_all_mean = naive_text_ghg_all_sum / naive_text_count
    blended_ghg_all_sum = con.execute(
        f"""SELECT COALESCE(SUM(TRY_CAST(greenhouse_gas_score AS DOUBLE)), 0)
             FROM fact_fuel_economy_vehicle WHERE {blended_where}"""
    ).fetchone()[0]
    blended_ghg_all_mean = blended_ghg_all_sum / blended_count

    assert source_rows == 2500
    assert blended_count == 4
    assert range_available_rows == 4
    assert range_sum == 2180.0
    assert ghg_available_rows == 3
    assert ghg_sum == 30.0
    assert average_range == 545.0
    assert average_ghg_score == 10.0
    assert naive_text_count == 18
    assert naive_text_range_sum == 4738.0
    assert naive_text_count != range_available_rows
    assert naive_text_range_mean != average_range
    assert naive_text_ghg_rows == 9
    assert naive_text_ghg_sum == 90.0
    assert naive_text_ghg_mean == 10.0
    assert naive_text_ghg_all_sum == 81.0
    assert naive_text_ghg_all_mean == 4.5
    assert blended_ghg_all_sum == 29.0
    assert blended_ghg_all_mean == 7.25
    assert naive_text_ghg_mean == average_ghg_score
    assert naive_text_ghg_rows != ghg_available_rows

    cohort_count_delta = int(blended_count - naive_text_count)
    range_mean_delta = round3(average_range - naive_text_range_mean)
    ghg_mean_delta = round3(average_ghg_score - naive_text_ghg_mean)
    naive_ghg_mean_delta = round3(average_ghg_score - blended_ghg_all_mean)
    assert cohort_count_delta == -14
    assert range_mean_delta == 281.778
    assert ghg_mean_delta == 0.0
    assert naive_ghg_mean_delta == 2.75

    independent = con.execute(
        """
        WITH parsed AS (
          SELECT
            lower(trim(json_extract_string(raw_record_json, '$.phevBlended'))) AS flag,
            TRY_CAST(json_extract_string(raw_record_json, '$.range') AS DOUBLE) AS range_v,
            TRY_CAST(json_extract_string(raw_record_json, '$.ghgScore') AS DOUBLE) AS ghg_v
          FROM fact_fuel_economy_vehicle
        )
        SELECT
          COUNT(*),
          AVG(CASE WHEN range_v > 0 THEN range_v END),
          AVG(CASE WHEN ghg_v >= 0 THEN ghg_v END),
          SUM(CASE WHEN ghg_v >= 0 THEN 1 ELSE 0 END)
        FROM parsed WHERE flag = 'true'
        """
    ).fetchone()
    assert independent[0] == blended_count
    assert independent[1] == average_range
    assert independent[2] == average_ghg_score
    assert independent[3] == ghg_available_rows

    fingerprints = {
        "source_rows": {"correct": int(source_rows), "naive": None, "tol": 0, "context": "rows"},
        "blended_flag_rows": {"correct": int(blended_count), "naive": int(naive_text_count), "tol": 0, "context": "vehicles"},
        "available_range_rows": {"correct": int(range_available_rows), "naive": int(naive_text_count), "tol": 0, "context": "range rows"},
        "available_range_sum": {"correct": float(range_sum), "naive": float(naive_text_range_sum), "tol": 0.001, "context": "miles"},
        "available_range_mean": {"correct": float(average_range), "naive": float(naive_text_range_mean), "tol": 0.001, "context": "miles"},
        "available_ghg_rows": {"correct": int(ghg_available_rows), "naive": int(blended_count), "tol": 0, "context": "blended score rows"},
        "available_ghg_sum": {"correct": float(ghg_sum), "naive": float(blended_ghg_all_sum), "tol": 0.001, "context": "blended score"},
        "available_ghg_mean": {"correct": float(average_ghg_score), "naive": float(blended_ghg_all_mean), "tol": 0.001, "context": "blended score"},
        "text_available_ghg_rows": {"correct": int(naive_text_ghg_rows), "naive": int(naive_text_count), "tol": 0, "context": "text-screen score rows"},
        "text_available_ghg_sum": {"correct": float(naive_text_ghg_sum), "naive": float(naive_text_ghg_all_sum), "tol": 0.001, "context": "text-screen score"},
        "text_available_ghg_mean": {"correct": float(naive_text_ghg_mean), "naive": float(naive_text_ghg_all_mean), "tol": 0.001, "context": "text-screen score"},
        "ghg_mean_delta": {"correct": float(ghg_mean_delta), "naive": float(naive_ghg_mean_delta), "tol": 0.0005, "context": "score difference"},
        "blended_cohort_rows": {"correct": int(blended_count), "naive": int(naive_text_count), "tol": 0, "context": "vehicles"},
        "text_screen_rows": {"correct": int(naive_text_count), "naive": int(blended_count), "tol": 0, "context": "vehicles"},
    }
    assert fingerprints["available_range_sum"]["correct"] != fingerprints["available_range_sum"]["naive"]
    assert fingerprints["available_ghg_sum"]["correct"] != fingerprints["available_ghg_sum"]["naive"]
    assert fingerprints["ghg_mean_delta"]["correct"] != fingerprints["ghg_mean_delta"]["naive"]

    answer = {
        "cohort_count_delta": cohort_count_delta,
        "range_mean_delta": range_mean_delta,
        "ghg_mean_delta": ghg_mean_delta,
        "blended_cohort_rows": int(blended_count),
        "text_screen_rows": int(naive_text_count),
        "available_ghg_rows": int(ghg_available_rows),
    }
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:typed fuel columns and raw_record_json field extraction",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
