import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "eu_electricity_market.05"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"


def severity(expected_hours, missing_values):
    if missing_values == 0:
        return "complete"
    if missing_values / expected_hours <= 0.01:
        return "warning"
    return "critical"


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)

    rows = con.execute(
        """
        WITH years AS (
            SELECT year, COUNT(*)::BIGINT AS expected_hours
            FROM dim_time_hour
            GROUP BY year
        ),
        prices AS (
            SELECT bidding_zone_id, year,
                   COUNT(*)::BIGINT AS fact_rows,
                   COUNT(day_ahead_price_eur_mwh)::BIGINT AS observed_values,
                   COUNT(*) FILTER (WHERE day_ahead_price_eur_mwh = 0)::BIGINT AS zero_values,
                   COUNT(*) FILTER (WHERE day_ahead_price_eur_mwh < 0)::BIGINT AS negative_values,
                   COUNT(*) FILTER (WHERE day_ahead_price_eur_mwh IS NULL)::BIGINT AS null_values
            FROM fact_price_hourly
            GROUP BY bidding_zone_id, year
        )
        SELECT y.year, z.bidding_zone_id, y.expected_hours,
               COALESCE(p.fact_rows, 0)::BIGINT AS fact_rows,
               COALESCE(p.observed_values, 0)::BIGINT AS observed_values,
               COALESCE(p.zero_values, 0)::BIGINT AS zero_values,
               COALESCE(p.negative_values, 0)::BIGINT AS negative_values,
               COALESCE(p.null_values, 0)::BIGINT AS null_values
        FROM years y
        CROSS JOIN dim_bidding_zone z
        LEFT JOIN prices p
          ON p.year = y.year AND p.bidding_zone_id = z.bidding_zone_id
        ORDER BY y.year, z.bidding_zone_id
        """
    ).fetchall()

    assert len(rows) == 40
    assert sum(r[2] for r in rows) == 263040
    assert sum(r[3] for r in rows) == 255024
    assert sum(r[4] for r in rows) == 243171
    assert sum(r[7] for r in rows) == 11853

    answer_rows = []
    findings = []
    for year, zone, expected, fact_rows, observed, zeros, negatives, null_values in rows:
        missing = int(expected - observed)
        item = {
            "year": int(year),
            "zone": str(zone),
            "expected_hours": int(expected),
            "observed_values": int(observed),
            "missing_values": missing,
            "zero_values": int(zeros),
            "negative_values": int(negatives),
            "severity": severity(int(expected), missing),
        }
        answer_rows.append(item)
        absent_rows = int(expected - fact_rows)
        if absent_rows:
            findings.append({
                "defect_kind": "absent_price_rows",
                "location": {"year": int(year), "zone": str(zone)},
                "magnitude": absent_rows,
                "evidence": "expected UTC spine rows minus fact rows",
            })
        if null_values:
            findings.append({
                "defect_kind": "null_price_values",
                "location": {"year": int(year), "zone": str(zone)},
                "magnitude": int(null_values),
                "evidence": "fact rows with NULL day-ahead price",
            })

    expected_spine_hours = con.execute("SELECT COUNT(*)::BIGINT FROM dim_time_hour").fetchone()[0]
    assert expected_spine_hours == 26304

    answer = {        "findings": answer_rows,
        "quality_findings": findings,
        "coverage_matrix_cells": int(len(rows)),
        "expected_spine_hours": int(expected_spine_hours),
        "price_fact_rows": int(sum(r[3] for r in rows)),
        "total_missing_values": int(sum(i["missing_values"] for i in answer_rows)),
    }
    assert findings == [
        {"defect_kind": "absent_price_rows", "location": {"year": 2024, "zone": "IT-NORD"}, "magnitude": 1, "evidence": "expected UTC spine rows minus fact rows"},
        {"defect_kind": "null_price_values", "location": {"year": 2025, "zone": "BE"}, "magnitude": 24, "evidence": "fact rows with NULL day-ahead price"},
        {"defect_kind": "absent_price_rows", "location": {"year": 2025, "zone": "FR"}, "magnitude": 8015, "evidence": "expected UTC spine rows minus fact rows"},
        {"defect_kind": "null_price_values", "location": {"year": 2025, "zone": "IT-NORD"}, "magnitude": 6550, "evidence": "fact rows with NULL day-ahead price"},
        {"defect_kind": "null_price_values", "location": {"year": 2025, "zone": "NO2"}, "magnitude": 5279, "evidence": "fact rows with NULL day-ahead price"},
    ]

    direct = con.execute(
        """
        SELECT year, bidding_zone_id,
               COUNT(day_ahead_price_eur_mwh)::BIGINT AS observed_values,
               COUNT(*) FILTER (WHERE day_ahead_price_eur_mwh = 0)::BIGINT AS zero_values,
               COUNT(*) FILTER (WHERE day_ahead_price_eur_mwh < 0)::BIGINT AS negative_values
        FROM fact_price_hourly
        GROUP BY year, bidding_zone_id
        ORDER BY year, bidding_zone_id
        """
    ).fetchall()
    direct_map = {(int(y), str(z)): (int(o), int(zz), int(nn)) for y, z, o, zz, nn in direct}
    for item in answer_rows:
        key = (item["year"], item["zone"])
        if key in direct_map:
            assert direct_map[key] == (item["observed_values"], item["zero_values"], item["negative_values"])
        else:
            assert item["observed_values"] == item["zero_values"] == item["negative_values"] == 0

    duplicate_key_groups = con.execute(
        """
        SELECT COUNT(*)::BIGINT FROM (
            SELECT bidding_zone_id, ts_utc
            FROM fact_price_hourly
            GROUP BY bidding_zone_id, ts_utc
            HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
    assert duplicate_key_groups == 0

    fr_2025_absent = next(i for i in answer_rows if i["year"] == 2025 and i["zone"] == "FR")["missing_values"]
    it_2025_observed = next(i for i in answer_rows if i["year"] == 2025 and i["zone"] == "IT-NORD")["observed_values"]
    it_2025_item = next(i for i in answer_rows if i["year"] == 2025 and i["zone"] == "IT-NORD")
    it_2025_null = next(r[7] for r in rows if r[0] == 2025 and r[1] == "IT-NORD")
    fingerprints = {
        "coverage_matrix_cells": {"correct": len(rows), "naive": 4, "tol": 0, "context": "zone-year cells"},
        "expected_spine_hours": {"correct": int(expected_spine_hours), "naive": 35040, "tol": 0, "context": "UTC hours"},
        "price_fact_rows": {"correct": int(sum(r[3] for r in rows)), "naive": 263040, "tol": 0, "context": "price rows"},
        "total_missing_values": {"correct": int(sum(i["missing_values"] for i in answer_rows)), "naive": 0, "tol": 0, "context": "missing price observations"},
        "fr_2025_missing_values": {"correct": int(fr_2025_absent), "naive": 0, "tol": 0, "context": "FR missing hours"},
        "it_nord_2025_observed_values": {"correct": int(it_2025_observed), "naive": 8760, "tol": 0, "context": "IT-NORD observed values"},
        "it_nord_2025_zero_filled_zero_values": {"correct": int(it_2025_item["zero_values"]), "naive": int(it_2025_item["zero_values"] + it_2025_null), "tol": 0, "context": "IT-NORD zero prices"},
        "duplicate_key_groups": {"correct": int(duplicate_key_groups), "naive": None, "tol": 0, "context": "duplicate price keys"},
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:zone_year_matrix_vs_direct_fact_grouping",
        "fingerprints": fingerprints,
    }, sort_keys=False, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
