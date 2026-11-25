"""Runtime DuckDB core for PW-JIT-02 fuel-consumption reconciliation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb

DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"


def compute(state, plant_id, year, month):
    """Reconcile EIA-923 fuel-consumption fields for one plant-month."""
    con = duckdb.connect(DB, read_only=True)
    try:
        base = """
            SELECT energy_source_code,
                   try_cast(total_fuel_consumption_mmbtu AS DOUBLE) AS total_value,
                   try_cast(elec_fuel_consumption_mmbtu AS DOUBLE) AS electric_value
            FROM fact_eia923_fuel_consumption
            WHERE \"Plant State\" = ? AND plant_id_eia = ?
              AND report_year = ? AND year = ? AND report_month = ?
        """
        params = [state, str(plant_id), int(year), int(year), int(month)]
        source_rows = con.execute("SELECT count(*) FROM (" + base + ")", params).fetchone()[0]
        sentinel_rows = con.execute(
            "SELECT count(*) FROM (" + base + ") WHERE total_value IS NULL OR electric_value IS NULL",
            params,
        ).fetchone()[0]
        total, electric = con.execute(
            "SELECT sum(total_value), sum(electric_value) FROM (" + base + ")",
            params,
        ).fetchone()
        total = float(total or 0.0)
        electric = float(electric or 0.0)
        fuels = con.execute(
            """
            WITH f AS (
              SELECT energy_source_code,
                     try_cast(total_fuel_consumption_mmbtu AS DOUBLE) AS v
              FROM fact_eia923_fuel_consumption
              WHERE "Plant State" = ? AND plant_id_eia = ?
                AND report_year = ? AND year = ? AND report_month = ?
                AND try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL
            ), g AS (
              SELECT energy_source_code, sum(v) AS fuel_total
              FROM f GROUP BY energy_source_code
            )
            SELECT energy_source_code, fuel_total
            FROM g ORDER BY fuel_total DESC, energy_source_code ASC LIMIT 3
            """,
            params,
        ).fetchall()
        denominator = total
        answer = {
            "plant_id_eia": str(plant_id),
            "state": state,
            "period": f"{int(year):04d}-{int(month):02d}",
            "source_rows": int(source_rows),
            "sentinel_rows": int(sentinel_rows),
            "total_fuel_consumption_mmbtu": int(round(total)),
            "electricity_fuel_consumption_mmbtu": int(round(electric)),
            "non_electric_fuel_mmbtu": int(round(total - electric)),
            "top_fuels": [
                {
                    "energy_source_code": code,
                    "total_fuel_consumption_mmbtu": int(round(value)),
                    "share": float(round(value / denominator, 6)) if denominator else 0.0,
                }
                for code, value in fuels
            ],
        }
        national = con.execute(
            """
            SELECT sum(try_cast(total_fuel_consumption_mmbtu AS DOUBLE))
            FROM fact_eia923_fuel_consumption
            WHERE report_year = ? AND year = ? AND report_month = ?
              AND try_cast(total_fuel_consumption_mmbtu AS DOUBLE) IS NOT NULL
            """,
            [int(year), int(year), int(month)],
        ).fetchone()[0]
        naive_top = float(fuels[0][1] / national) if fuels and national else 0.0
        fingerprints = {
            "source_rows": {"correct": int(source_rows), "naive": int(con.execute(
                "SELECT count(*) FROM fact_eia923_fuel_consumption WHERE plant_id_eia = ?", [str(plant_id)]
            ).fetchone()[0]), "tol": 0, "context": "rows"},
            "sentinel_rows": {"correct": int(sentinel_rows), "naive": 0, "tol": 0, "context": "rows"},
            "total_fuel_consumption_mmbtu": {"correct": total, "naive": float(national or 0.0), "tol": 1e-6, "context": "MMBtu"},
            "top1_share": {"correct": float(fuels[0][1] / denominator) if fuels and denominator else 0.0, "naive": naive_top, "tol": 1e-9, "context": "fraction"},
            "year_month_consistency": {"correct": int(source_rows), "naive": int(con.execute(
                "SELECT count(*) FROM fact_eia923_fuel_consumption WHERE \"Plant State\" = ? AND plant_id_eia = ? AND report_year = ?",
                [state, str(plant_id), int(year)],
            ).fetchone()[0]), "tol": 0, "context": "rows"},
        }


        fingerprints = {
            name: value for name, value in fingerprints.items()
            if value.get("naive") is None or value.get("correct") != value.get("naive")
        }
        checks = {"rows": int(source_rows), "sentinel_rows": int(sentinel_rows)}
        return answer, fingerprints, checks
    finally:
        con.close()


def compute_source_detail(state, plant_id, year, month):
    """Return the reconciliation plus the complete source-level ledger for one plant-month.

    This additive helper is used by a rebuilt R3 task that must reconcile every
    source category, including zero-valued categories, rather than only the
    leading three returned by ``compute``.
    """
    answer, fingerprints, checks = compute(state, plant_id, year, month)
    con = duckdb.connect(DB, read_only=True)
    try:
        rows = con.execute(
            """
            WITH f AS (
              SELECT energy_source_code,
                     try_cast(total_fuel_consumption_mmbtu AS DOUBLE) AS v
              FROM fact_eia923_fuel_consumption
              WHERE "Plant State" = ? AND plant_id_eia = ?
                AND report_year = ? AND year = ? AND report_month = ?
            ), g AS (
              SELECT energy_source_code, sum(v) AS source_heat,
                     count(*) AS source_rows,
                     count(*) FILTER (WHERE v IS NULL) AS sentinel_rows
              FROM f GROUP BY energy_source_code
            )
            SELECT energy_source_code, source_rows, sentinel_rows,
                   round(coalesce(source_heat, 0), 0) AS source_heat
            FROM g ORDER BY source_heat DESC, energy_source_code ASC
            """,
            [state, str(plant_id), int(year), int(year), int(month)],
        ).fetchall()
        answer = dict(answer)
        answer["source_detail"] = [
            {"energy_source_code": code, "source_rows": int(n),
             "sentinel_rows": int(s), "total_fuel_consumption_mmbtu": int(round(v))}
            for code, n, s, v in rows
        ]
        return answer, fingerprints, checks
    finally:
        con.close()
