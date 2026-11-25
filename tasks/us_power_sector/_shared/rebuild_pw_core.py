"""Read-only runtime calculations for the eight rebuilt power-sector tasks.

The functions deliberately derive every answer value from the scenario DuckDB at
runtime.  They keep the two vintage columns and the page-level string measures
visible so a solver must reconcile grain, sentinels, and denominators.
"""
from __future__ import annotations
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import duckdb

DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"


def _connect():
    return duckdb.connect(DB, read_only=True)


def _fp(correct, naive, context, tol=0):
    if correct == naive:
        return None
    return {"correct": correct, "naive": naive, "tol": tol, "context": context}


def compute_generation(state: str, year: int):
    con = _connect()
    try:
        where = '"Plant State" = ? AND report_year = ? AND year = ?'
        params = [state, int(year), int(year)]
        rows, sentinels, negatives = con.execute(
            f"""SELECT count(*),
                       count(*) FILTER (WHERE try_cast(net_generation_mwh AS DOUBLE) IS NULL),
                       count(*) FILTER (WHERE try_cast(net_generation_mwh AS DOUBLE) < 0)
                FROM fact_eia923_generation WHERE {where}""", params
        ).fetchone()
        total = con.execute(
            f"""SELECT sum(try_cast(net_generation_mwh AS DOUBLE))
               FROM fact_eia923_generation
               WHERE {where} AND try_cast(net_generation_mwh AS DOUBLE) IS NOT NULL""",
            params,
        ).fetchone()[0]
        total = float(total or 0.0)
        fuels = con.execute(
            f"""WITH f AS (
                    SELECT energy_source_code, try_cast(net_generation_mwh AS DOUBLE) AS v
                    FROM fact_eia923_generation
                    WHERE {where} AND try_cast(net_generation_mwh AS DOUBLE) IS NOT NULL
                ), g AS (
                    SELECT energy_source_code, sum(v) AS fuel_total
                    FROM f GROUP BY energy_source_code
                )
                SELECT energy_source_code, fuel_total, round(fuel_total / ?, 6)
                FROM g ORDER BY fuel_total DESC, energy_source_code ASC LIMIT 3""",
            params + [total],
        ).fetchall()
        answer = {
            "filtered_rows": int(rows),
            "sentinel_rows": int(sentinels),
            "negative_rows": int(negatives),
            "total_net_generation_mwh": int(round(total)),
            "top_fuels": [
                {"energy_source_code": code, "net_generation_mwh": int(round(float(value))), "share": float(share)}
                for code, value, share in fuels
            ],
        }
        national = con.execute(
            """SELECT sum(try_cast(net_generation_mwh AS DOUBLE))
               FROM fact_eia923_generation
               WHERE report_year = ? AND year = ?
                 AND try_cast(net_generation_mwh AS DOUBLE) IS NOT NULL""",
            [int(year), int(year)],
        ).fetchone()[0]
        state_rows = con.execute(
            'SELECT count(*) FROM fact_eia923_generation WHERE "Plant State" = ?', [state]
        ).fetchone()[0]
        fingerprints = {
            "filtered_rows": _fp(int(rows), int(state_rows), "state-year rows"),
            "sentinel_rows": _fp(int(sentinels), 0, "literal-dot rows"),
            "negative_rows": _fp(int(negatives), 0, "negative net-generation rows"),
            "state_year_total": _fp(total, float(national), "MWh", 1e-6),
            "top1_share": _fp(float(fuels[0][2]), float(fuels[0][1] / national), "share", 1e-9),
            "year_column_consistency": _fp(int(rows), int(state_rows), "rows with both vintage columns"),
        }
        return answer, fingerprints, {"rows": int(rows), "sentinel_rows": int(sentinels), "negative_rows": int(negatives)}
    finally:
        con.close()


def compute_fuel(state: str, plant_id: str, year: int, month: int):
    con = _connect()
    try:
        where = '"Plant State" = ? AND plant_id_eia = ? AND report_year = ? AND year = ? AND report_month = ?'
        params = [state, str(plant_id), int(year), int(year), int(month)]
        row = con.execute(
            f"""SELECT count(*),
                       count(*) FILTER (WHERE try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL),
                       count(*) FILTER (WHERE try_cast(elec_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL),
                       count(DISTINCT energy_source_code), count(DISTINCT prime_mover_code),
                       count(*) FILTER (WHERE try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NULL
                                          OR try_cast(elec_fuel_consumption_mmbtu AS DOUBLE) IS NULL),
                       sum(try_cast(total_fuel_consumption_mmbtu AS DOUBLE)),
                       sum(try_cast(elec_fuel_consumption_mmbtu AS DOUBLE))
                FROM fact_eia923_fuel_consumption WHERE {where}""", params
        ).fetchone()
        rows, numeric_total_rows, numeric_electric_rows, source_count, prime_count, sentinels, total, electric = row
        total = float(total or 0.0)
        electric = float(electric or 0.0)
        fuels = con.execute(
            f"""WITH f AS (
                    SELECT energy_source_code, try_cast(total_fuel_consumption_mmbtu AS DOUBLE) AS v
                    FROM fact_eia923_fuel_consumption
                    WHERE {where} AND try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL
                ), g AS (
                    SELECT energy_source_code, sum(v) AS fuel_total
                    FROM f GROUP BY energy_source_code
                )
                SELECT energy_source_code, fuel_total
                FROM g ORDER BY fuel_total DESC, energy_source_code ASC LIMIT 3""",
            params,
        ).fetchall()
        answer = {
            "source_rows": int(rows),
            "sentinel_rows": int(sentinels),
            "numeric_total_rows": int(numeric_total_rows),
            "numeric_electric_rows": int(numeric_electric_rows),
            "energy_source_count": int(source_count),
            "prime_mover_count": int(prime_count),
            "total_fuel_consumption_mmbtu": int(round(total)),
            "electricity_fuel_consumption_mmbtu": int(round(electric)),
            "non_electric_fuel_mmbtu": int(round(total - electric)),
            "top_fuels": [
                {
                    "energy_source_code": code,
                    "total_fuel_consumption_mmbtu": int(round(float(value))),
                    "share": float(round(float(value) / total, 6)) if total else 0.0,
                }
                for code, value in fuels
            ],
        }
        plant_all = "plant_id_eia = ?"
        plant_year = '"Plant State" = ? AND plant_id_eia = ? AND report_year = ?'
        all_rows, all_numeric_total, all_numeric_electric, all_sources, all_primes = con.execute(
            f"""SELECT count(*),
                       count(*) FILTER (WHERE try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL),
                       count(*) FILTER (WHERE try_cast(elec_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL),
                       count(DISTINCT energy_source_code), count(DISTINCT prime_mover_code)
                FROM fact_eia923_fuel_consumption WHERE {plant_all}""", [str(plant_id)]
        ).fetchone()
        year_rows = con.execute(
            f"SELECT count(*) FROM fact_eia923_fuel_consumption WHERE {plant_year}",
            [state, str(plant_id), int(year)],
        ).fetchone()[0]
        plant_sum = con.execute(
            f"SELECT sum(try_cast(total_fuel_consumption_mmbtu AS DOUBLE)) FROM fact_eia923_fuel_consumption WHERE {plant_all}",
            [str(plant_id)],
        ).fetchone()[0]
        national = con.execute(
            """SELECT sum(try_cast(total_fuel_consumption_mmbtu AS DOUBLE))
               FROM fact_eia923_fuel_consumption
               WHERE report_year = ? AND year = ? AND report_month = ?
                 AND try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL""",
            [int(year), int(year), int(month)],
        ).fetchone()[0]
        fingerprints = {
            "source_rows": _fp(int(rows), int(all_rows), "plant-month rows"),
            "year_month_consistency": _fp(int(rows), int(year_rows), "rows with both year columns and month"),
            "numeric_total_rows": _fp(int(numeric_total_rows), int(all_numeric_total), "numeric total rows"),
            "numeric_electric_rows": _fp(int(numeric_electric_rows), int(all_numeric_electric), "numeric electricity rows"),
            "energy_source_count": _fp(int(source_count), int(all_sources), "energy-source grain"),
            "prime_mover_count": _fp(int(prime_count), int(all_primes), "prime-mover grain"),
            "total_fuel_consumption_mmbtu": _fp(total, float(plant_sum or 0.0), "MMBtu", 1e-6),
            "top1_share": _fp(float(fuels[0][1] / total) if fuels and total else 0.0,
                              float(fuels[0][1] / national) if fuels and national else 0.0,
                              "plant-month share", 1e-9),
        }


        if int(sentinels) != 0:
            fingerprints["sentinel_rows"] = _fp(int(sentinels), 0, "literal-dot rows")
        fingerprints = {k: v for k, v in fingerprints.items() if v is not None}
        return answer, fingerprints, {"rows": int(rows), "sentinel_rows": int(sentinels)}
    finally:
        con.close()
