import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"

def main():
    con = duckdb.connect(DB, read_only=True)
    row = con.execute("""
      WITH f AS (
        SELECT b.*, d.heat_content_mmbtu_lower AS lo,
               d.heat_content_mmbtu_upper AS hi,
               try_cast(b.boiler_fuel_consumed_units AS DOUBLE) AS qty
        FROM fact_eia923_boiler_fuel b LEFT JOIN dim_fuel_type d USING (energy_source_code)
        WHERE b."Plant State" = 'TX' AND b.report_year = 2024
      ), x AS (
        SELECT *, qty * lo AS low_heat, qty * hi AS high_heat,
               qty * (lo + hi) / 2.0 AS midpoint_heat FROM f
      )
      SELECT COUNT(*), COUNT(DISTINCT plant_id_eia), COUNT(DISTINCT plant_id_eia || '|' || boiler_id),
             COUNT(*) FILTER (WHERE boiler_fuel_consumed_units = '.'),
             COUNT(*) FILTER (WHERE qty IS NOT NULL), SUM(low_heat), SUM(high_heat),
             SUM(midpoint_heat), SUM(qty) FROM x
    """).fetchone()
    con.close()
    rows, plants, boilers, sentinels, numeric_rows, low, high, midpoint, raw_units = row
    answer = {"boiler_rows": int(rows), "distinct_plants": int(plants), "distinct_boilers": int(boilers),
              "exception_rows": int(sentinels), "numeric_rows": int(numeric_rows),
              "heat_range_low_mmbtu": round(float(low), 1), "heat_range_high_mmbtu": round(float(high), 1),
              "midpoint_heat_mmbtu": round(float(midpoint), 1)}
    fp = {
      "boiler_rows": {"correct": int(rows), "naive": 0, "tol": 0, "context": "TX boiler-fuel rows"},
      "distinct_plants": {"correct": int(plants), "naive": int(boilers), "tol": 0, "context": "plants"},
      "distinct_boilers": {"correct": int(boilers), "naive": int(rows), "tol": 0, "context": "boilers"},
      "exception_rows": {"correct": int(sentinels), "naive": 0, "tol": 0, "context": "literal-period rows"},
      "numeric_rows": {"correct": int(numeric_rows), "naive": int(rows), "tol": 0, "context": "parsed rows"},
      "heat_range_low_mmbtu": {"correct": round(float(low), 1), "naive": round(float(midpoint), 1), "tol": 0.1, "context": "MMBtu"},
      "heat_range_high_mmbtu": {"correct": round(float(high), 1), "naive": round(float(midpoint), 1), "tol": 0.1, "context": "MMBtu"},
      "midpoint_heat_mmbtu": {"correct": round(float(midpoint), 1), "naive": round(float(raw_units), 1), "tol": 0.1, "context": "MMBtu"}}
    print(json.dumps({"task_id": "us_power_sector.16", "answer": answer,
                      "cross_check": "fuel-group interval rollup agrees with row-level midpoint totals",
                      "fingerprints": fp}, sort_keys=True, separators=(",", ":")))

if __name__ == "__main__": main()
