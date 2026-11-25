"""Compute the July review of Q4 corn positioning from read-only COT data."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from pathlib import Path

import duckdb


def compute():
    root = Path(_DATA_ROOT) / "us_agriculture_commodities"
    os.chdir(root)
    with duckdb.connect(str(root / "output/duckdb/us_agriculture_commodities.duckdb"), read_only=True) as con:
        rows = con.execute("""
            SELECT report_tuesday, m_money_long, m_money_short
            FROM fact_cot_disaggregated_weekly
            WHERE cftc_contract_market_code = '002602'
              AND futonly_or_combined = 'FutOnly'
              AND report_tuesday BETWEEN DATE '2025-10-01' AND DATE '2025-12-31'
            ORDER BY report_tuesday
        """).fetchall()
        assert rows and len(rows) == len({r[0] for r in rows})
        assert all(value is not None for row in rows for value in row)
        net = [long - short for _, long, short in rows]
        gross = [long + short for _, long, short in rows]
        peak = max(range(len(rows)), key=lambda i: net[i])
        gross_peak = max(range(len(rows)), key=lambda i: gross[i])
        answer = {
            "mean_managed_money_position_contracts": round(sum(net) / len(net), 2),
            "closing_managed_money_position_contracts": net[-1],
            "managed_money_position_change_contracts": net[-1] - net[0],
            "managed_money_position_report_date": rows[peak][0].isoformat(),
            "long_position_report_count": sum(value > 0 for value in net),
        }
        naive = {
            "mean_managed_money_position_contracts": round(sum(gross) / len(gross), 2),
            "closing_managed_money_position_contracts": gross[-1],
            "managed_money_position_change_contracts": gross[-1] - gross[0],
            "managed_money_position_report_date": rows[gross_peak][0].isoformat(),
            "long_position_report_count": sum(value > 0 for value in gross),
        }
        sql = con.execute("""
            SELECT avg(m_money_long - m_money_short),
                   count(*) FILTER (WHERE m_money_long > m_money_short)
            FROM fact_cot_disaggregated_weekly
            WHERE cftc_contract_market_code = '002602'
              AND futonly_or_combined = 'FutOnly'
              AND report_tuesday BETWEEN DATE '2025-10-01' AND DATE '2025-12-31'
        """).fetchone()
        assert round(sql[0], 2) == answer["mean_managed_money_position_contracts"]
        assert sql[1] == answer["long_position_report_count"]
    fingerprints = {}
    for field, correct in answer.items():
        assert correct != naive[field]
        unit = "report date" if field.endswith("date") else "reports" if field.endswith("count") else "contracts"
        fingerprints[field] = {"correct": correct, "naive": naive[field],
                               "tol": 0.01 if field.startswith("mean_") else 0,
                               "context": unit}
    return {"task_id": Path(__file__).resolve().parents[1].name,
            "answer": answer, "fingerprints": fingerprints,
            "cross_check": {"report_count": len(rows), "sql_mean_and_positive_count_agree": True}}


if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True))
