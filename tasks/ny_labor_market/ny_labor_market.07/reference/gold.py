import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "ny_labor_market.07"
SCENARIO = f"{_DATA_ROOT}/ny_labor_market"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)

    bridge_codes, bridge_missing = con.execute(
        """
        SELECT count(*)::BIGINT,
               count(*) FILTER (WHERE qcew_industry_code IS NULL OR trim(qcew_industry_code) = '')::BIGINT
        FROM xw_ces_industry_naics
        """
    ).fetchone()
    bridge_dupes = con.execute(
        """
        SELECT COALESCE(sum(n - 1), 0)::BIGINT
        FROM (
          SELECT ces_industry_code, count(*) AS n
          FROM xw_ces_industry_naics
          GROUP BY ces_industry_code
        )
        """
    ).fetchone()[0]
    assert bridge_codes == 310
    assert bridge_missing == 39
    assert bridge_dupes == 0

    series_total, series_missing = con.execute(
        """
        SELECT count(*)::BIGINT,
               count(*) FILTER (WHERE qcew_industry_code IS NULL OR trim(qcew_industry_code) = '')::BIGINT
        FROM (
          SELECT d.series_id, m.qcew_industry_code
          FROM dim_ces_series_ny AS d
          LEFT JOIN xw_ces_industry_naics AS m
            ON d.industry_code = m.ces_industry_code
        )
        """
    ).fetchone()
    assert series_total == 979
    assert series_missing == 426

    fact_total, fact_missing = con.execute(
        """
        SELECT count(*)::BIGINT,
               count(*) FILTER (WHERE qcew_industry_code IS NULL OR trim(qcew_industry_code) = '')::BIGINT
        FROM fact_ces_monthly_ny AS f
        JOIN dim_ces_series_ny AS d USING (series_id)
        LEFT JOIN xw_ces_industry_naics AS m
          ON d.industry_code = m.ces_industry_code
        """
    ).fetchone()
    assert fact_total == 95942
    assert fact_missing == 41748
    retained = fact_total - fact_missing
    retained_pct = round(100.0 * retained / fact_total, 2)
    assert retained == 54194
    assert retained_pct == 56.49

    naive_bridge_missing = con.execute(
        "SELECT count(*) - count(*) FROM xw_ces_industry_naics"
    ).fetchone()[0]
    naive_series_missing = con.execute(
        "SELECT count(*) - count(*) FROM dim_ces_series_ny"
    ).fetchone()[0]
    naive_fact_missing = con.execute(
        "SELECT count(*) - count(*) FROM fact_ces_monthly_ny"
    ).fetchone()[0]
    naive_retained_pct = round(100.0 * fact_total / fact_total, 2)
    assert naive_bridge_missing != bridge_missing
    assert naive_series_missing != series_missing
    assert naive_fact_missing != fact_missing
    assert naive_retained_pct != retained_pct

    check = con.execute(
        """
        WITH unmapped AS (
          SELECT ces_industry_code
          FROM xw_ces_industry_naics
          WHERE qcew_industry_code IS NULL OR trim(qcew_industry_code) = ''
        ),
        series AS (
          SELECT d.series_id, d.industry_code
          FROM dim_ces_series_ny AS d
        )
        SELECT
          (SELECT count(*) FROM fact_ces_monthly_ny) -
          (SELECT count(*)
           FROM fact_ces_monthly_ny f
           JOIN series s USING (series_id)
           WHERE s.industry_code IN (SELECT ces_industry_code FROM unmapped)),
          (SELECT count(*) FROM fact_ces_monthly_ny)
        """
    ).fetchone()
    assert check == (retained, fact_total)

    answer = {
        "bridge_codes_without_match": int(bridge_missing),
        "series_without_match": int(series_missing),
        "fact_rows_without_match": int(fact_missing),
        "retained_share_percent": retained_pct,
    }
    fingerprints = {
        "bridge_codes_total": {"correct": int(bridge_codes), "naive": None, "tol": 0, "context": "bridge codes"},
        "bridge_codes_without_match": {"correct": int(bridge_missing), "naive": 0, "tol": 0, "context": "bridge codes"},
        "series_without_match": {"correct": int(series_missing), "naive": 0, "tol": 0, "context": "series"},
        "fact_rows_without_match": {"correct": int(fact_missing), "naive": 0, "tol": 0, "context": "fact rows"},
        "fact_rows_retained": {"correct": int(retained), "naive": int(fact_total), "tol": 0, "context": "retained rows"},
        "retained_share_percent": {"correct": retained_pct, "naive": naive_retained_pct, "tol": 0.005, "context": "percent"},
        "bridge_duplicate_rows": {"correct": int(bridge_dupes), "naive": None, "tol": 0, "context": "duplicate bridge keys"},
    }
    out = {"task_id": TASK_ID, "answer": answer,
           "cross_check": "agree:bridge,series,fact coverage and retained share",
           "fingerprints": fingerprints}
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
