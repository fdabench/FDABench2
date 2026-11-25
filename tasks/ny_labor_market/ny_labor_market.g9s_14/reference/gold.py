#!/usr/bin/env python3
"""Reconcile federal QCEW disclosure handling for the dashboard audit."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from g9s_gold_core import _con, emit


def calculate():
    con = _con()
    rows = con.execute("""
        SELECT disclosure_code, TRY_CAST(qtrly_estabs AS DOUBLE)
        FROM fact_qcew_quarterly_ny WHERE year=? AND qtr=?
    """, [2024, "1"]).fetchall()
    assert rows and all(value is not None for _, value in rows)
    withheld = [value for code, value in rows if code == "-"]
    observed = [value for code, value in rows if code != "-"]
    blank = [value for code, value in rows if code is None]
    nonblank = [value for code, value in rows if code not in (None, "-")]
    assert withheld and blank and nonblank and all(value == 0 for value in withheld)
    production = sum(observed) / len(observed)
    zero_filled = sum(observed) / len(rows)
    blank_dropped = sum(nonblank) / len(nonblank)
    sql = con.execute("""
        SELECT COUNT(*) FILTER (WHERE disclosure_code='-'),
               COUNT(*) FILTER (WHERE disclosure_code IS DISTINCT FROM '-'),
               COUNT(*) FILTER (WHERE disclosure_code IS NULL),
               AVG(TRY_CAST(qtrly_estabs AS DOUBLE)) FILTER
                   (WHERE disclosure_code IS DISTINCT FROM '-'),
               AVG(CASE WHEN disclosure_code='-' THEN 0
                        ELSE TRY_CAST(qtrly_estabs AS DOUBLE) END),
               AVG(TRY_CAST(qtrly_estabs AS DOUBLE)) FILTER (WHERE disclosure_code <> '-')
        FROM fact_qcew_quarterly_ny WHERE year=? AND qtr=?
    """, [2024, "1"]).fetchone()
    answer = dict(zip([
        "suppressed_rows", "published_rows", "blank_disclosure_rows",
        "published_mean_establishments", "complete_extract_mean_establishments",
        "nonblank_only_mean_establishments",
    ], [len(withheld), len(observed), len(blank), round(production, 4),
        round(zero_filled, 4), round(blank_dropped, 4)]))
    assert list(answer.values()) == [*sql[:3], *(round(x, 4) for x in sql[3:])]
    naive = [len(rows), len(nonblank), len(withheld), round(zero_filled, 4),
             round(production, 4), round(production, 4)]
    fp = {name: {"correct": value, "naive": wrong,
                 "tol": 0.0001 if "mean" in name else 0,
                 "context": "establishments per source row" if "mean" in name else "rows"}
          for (name, value), wrong in zip(answer.items(), naive)}
    assert all(v["correct"] != v["naive"] for v in fp.values())
    con.close()
    return {"answer": answer, "fingerprints": fp,
            "cross_check": "Python disclosure partitions equal independent NULL-safe SQL counts and means"}


if __name__ == "__main__":
    emit("ny_labor_market.g9s_14", calculate())
