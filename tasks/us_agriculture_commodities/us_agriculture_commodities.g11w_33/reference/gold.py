"""Compute the September review of Q1 Chicago wheat market participation."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import statistics
from pathlib import Path

import duckdb


def compute():
    root = Path(_DATA_ROOT) / "us_agriculture_commodities"
    os.chdir(root)
    with duckdb.connect(str(root / "output/duckdb/us_agriculture_commodities.duckdb"), read_only=True) as con:
        rows = con.execute("""
            SELECT report_tuesday, open_interest_all, traders_tot_all
            FROM fact_cot_disaggregated_weekly
            WHERE cftc_contract_market_code = '001602'
              AND futonly_or_combined = 'FutOnly'
              AND report_tuesday BETWEEN DATE '2026-01-01' AND DATE '2026-03-31'
            ORDER BY report_tuesday
        """).fetchall()
        assert rows and len(rows) == len({r[0] for r in rows})
        assert all(value is not None for row in rows for value in row)
        peak = max(rows, key=lambda r: r[1])
        trader_peak = max(rows, key=lambda r: r[2])
        start, end = rows[0][1], rows[-1][1]
        answer = {
            "central_reportable_traders": statistics.median(r[2] for r in rows),
            "low_reportable_traders": min(r[2] for r in rows),
            "open_interest_contracts": peak[1],
            "open_interest_report_date": peak[0].isoformat(),
            "open_interest_change_percent": round((end / start - 1) * 100, 2),
        }
        naive = {
            "central_reportable_traders": round(statistics.mean(r[2] for r in rows), 2),
            "low_reportable_traders": rows[-1][2],
            "open_interest_contracts": sum(r[1] for r in rows),
            "open_interest_report_date": trader_peak[0].isoformat(),
            "open_interest_change_percent": round((end - start) / end * 100, 2),
        }
        sql = con.execute("""
            SELECT median(traders_tot_all), min(traders_tot_all), max(open_interest_all)
            FROM fact_cot_disaggregated_weekly
            WHERE cftc_contract_market_code = '001602'
              AND futonly_or_combined = 'FutOnly'
              AND report_tuesday BETWEEN DATE '2026-01-01' AND DATE '2026-03-31'
        """).fetchone()
        assert tuple(answer[k] for k in list(answer)[:3]) == sql
    fingerprints = {}
    for field, correct in answer.items():
        assert correct != naive[field]
        unit = "report date" if field.endswith("date") else "percent" if field.endswith(("pct", "percent")) else "traders" if field.endswith("traders") else "contracts"
        fingerprints[field] = {"correct": correct, "naive": naive[field],
                               "tol": 0.01 if field.endswith(("pct", "percent")) else 0, "context": unit}
    return {"task_id": Path(__file__).resolve().parents[1].name,
            "answer": answer, "fingerprints": fingerprints,
            "cross_check": {"report_count": len(rows), "opening_open_interest": start,
                            "closing_open_interest": end, "sql_summary_agrees": True}}


if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True))
