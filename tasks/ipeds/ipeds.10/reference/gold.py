#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import statistics

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
DB_PATH = "output/duckdb/ipeds.duckdb"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect(DB_PATH, read_only=True)

    row = con.execute(
        """
        WITH typed AS (
          SELECT unitid, control,
                 try_cast(earnings_md_10yr AS DOUBLE) AS earnings
          FROM fact_scorecard_institution
        )
        SELECT
          count(*) AS snapshot_rows,
          count(*) FILTER (WHERE control = '3') AS forprofit_institutions,
          count(*) FILTER (WHERE control = '3' AND earnings IS NOT NULL) AS usable_earnings,
          median(earnings) FILTER (WHERE control = '3') AS forprofit_median,
          avg(earnings) FILTER (WHERE control = '3') AS naive_average,
          median(earnings) FILTER (WHERE control IN ('2', '3')) AS naive_private_pool,
          count(*) FILTER (WHERE control IN ('2', '3')) AS naive_private_count
        FROM typed
        """
    ).fetchone()
    snapshot_rows = int(row[0])
    institutions = int(row[1])
    usable_earnings = int(row[2])
    unavailable_earnings = institutions - usable_earnings
    earnings_raw = float(row[3])
    naive_average_raw = float(row[4])
    naive_private_pool_raw = float(row[5])
    naive_private_count = int(row[6])
    earnings = int(round(earnings_raw))
    naive_average = int(round(naive_average_raw))
    naive_private_pool = int(round(naive_private_pool_raw))

    records = con.execute(
        "SELECT unitid, control, earnings_md_10yr FROM fact_scorecard_institution"
    ).fetchall()
    forprofit = [r for r in records if r[1] == "3"]
    values = []
    for _, _, raw in forprofit:
        try:
            values.append(float(raw))
        except (TypeError, ValueError):
            pass
    py_earnings = int(round(statistics.median(values)))
    duplicate_unitids = len(forprofit) - len({r[0] for r in forprofit})

    assert len(records) == snapshot_rows
    assert len(forprofit) == institutions
    assert len(values) == usable_earnings
    assert py_earnings == earnings
    assert duplicate_unitids == 0

    assert snapshot_rows == 6273
    assert institutions == 2325
    assert usable_earnings == 1745
    assert unavailable_earnings == 580
    assert earnings == 30072

    assert naive_private_count == 4226
    assert naive_private_count != institutions
    assert naive_average == 33445
    assert naive_average != earnings
    assert naive_private_pool == 38933
    assert naive_private_pool != earnings

    fingerprints = {
        "snapshot_row_count": {
            "correct": snapshot_rows, "naive": None, "tol": 0, "context": "rows"
        },
        "forprofit_institution_count": {
            "correct": institutions, "naive": naive_private_count,
            "tol": 0, "context": "institutions"
        },
        "forprofit_numeric_earnings_count": {
            "correct": usable_earnings, "naive": institutions,
            "tol": 0, "context": "earnings rows"
        },
        "unavailable_earnings_rows": {
            "correct": unavailable_earnings, "naive": 0,
            "tol": 0, "context": "unavailable rows"
        },
        "forprofit_earnings_headline": {
            "correct": earnings, "naive": naive_average,
            "tol": 0, "context": "dollars"
        },
        "private_pool_median_headline": {
            "correct": earnings, "naive": naive_private_pool,
            "tol": 0, "context": "dollars"
        },
        "duplicate_forprofit_unitids": {
            "correct": duplicate_unitids, "naive": None,
            "tol": 0, "context": "duplicate rows"
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {"snapshot_rows": snapshot_rows, "institutions": institutions,
              "usable_earnings": usable_earnings,
              "unavailable_earnings": unavailable_earnings, "earnings": earnings}
    print(json.dumps({
        "task_id": "ipeds.10",
        "answer": answer,
        "cross_check": "agree:duckdb-median-and-python-recomputation",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
