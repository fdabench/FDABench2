"""July energy tie-out, not an operating-duration inventory.

EPA Part 75 technical Q&A: operating_time_hours measures the operated
fraction of a clock hour. EIA-923 instructions: net output excludes station
service. A deficit here is a scope-review lead, not proof of a meter error.
"""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

TASK_ID = "us_power_sector.g8f_pw-r2-04_target"
DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"


def compute():
    with duckdb.connect(DB, read_only=True) as con:
        con.execute("SET threads=1")
        rows = con.execute("""
            WITH gross AS (
              SELECT plant_id_eia,
                     sum(gross_load_mw * operating_time_hours) AS energy,
                     sum(gross_load_mw) AS full_hour_energy
              FROM fact_cems_hourly_emissions
              WHERE state='TX' AND year=2023
                AND operating_datetime_utc >= TIMESTAMP '2023-07-01'
                AND operating_datetime_utc < TIMESTAMP '2023-08-01'
                AND gross_load_mw IS NOT NULL AND operating_time_hours IS NOT NULL
              GROUP BY plant_id_eia
            ), net AS (
              SELECT try_cast(plant_id_eia AS BIGINT) AS plant_id_eia,
                     sum(try_cast(net_generation_mwh AS DOUBLE)) AS energy
              FROM fact_eia923_generation
              WHERE "Plant State"='TX' AND report_year=2023 AND year=2023
                AND report_month=7
              GROUP BY plant_id_eia
            )
            SELECT g.plant_id_eia, g.energy, n.energy, g.full_hour_energy
            FROM gross g JOIN net n USING (plant_id_eia)
            WHERE n.energy>0 ORDER BY g.plant_id_eia
        """).fetchall()

    def reconcile(full_hours=False):
        deficits = [(int(p), float(net)-float(raw if full_hours else gross))
                    for p, gross, net, raw in rows
                    if net > (raw if full_hours else gross)]
        deficits.sort(key=lambda x: (-x[1], x[0]))
        return {
            "matched_plants": len(rows),
            "gross_generation_mwh": round(sum(float(r[3 if full_hours else 1]) for r in rows), 3),
            "deficit_plants": len(deficits),
            "net_excess_mwh": round(sum(d for _, d in deficits), 3),
            "follow_up_plants": [{"plant_id_eia": p, "net_excess_mwh": round(d, 3)}
                                 for p, d in deficits[:5]],
        }
    answer = reconcile()
    naive = reconcile(full_hours=True)
    fingerprints = {k: {"correct": answer[k], "naive": naive[k],
                         "tol": 0.001 if isinstance(answer[k], float) else 0,
                         "context": "Unweighted gross MW treated as full-hour MWh"}
                    for k in answer if answer[k] != naive[k]}
    return {"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}


if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True, separators=(",", ":")))
