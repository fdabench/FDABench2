"""Compute the August corn-receipts review from ERS facts and dimensions."""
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
            SELECT f.Year, s.state_name, f.Amount, f.unit_desc
            FROM fact_farm_income_annual f
            JOIN dim_ers_indicator d ON f.artificialKey = d.indicator_code
            JOIN dim_state s ON f.State = s.state_abbr
            WHERE f.State IN ('IA', 'IL', 'NE') AND f.Year IN (2023, 2024)
              AND d.indicator_part1 = 'Corn' AND d.indicator_part2 = 'All'
              AND lower(d.indicator_description) LIKE 'cash receipts value,%'
            ORDER BY f.Year, s.state_name
        """).fetchall()
        assert rows and len(rows) == len({(r[0], r[1]) for r in rows})
        assert all(r[2] is not None and r[3].strip() == '$1,000' for r in rows)
        by_year = {}
        for year, state, amount, _ in rows:
            by_year.setdefault(year, []).append((state.title(), amount))
        previous, current = sorted(by_year)
        assert {r[0] for r in by_year[previous]} == {r[0] for r in by_year[current]}
        prior_total = sum(amount for _, amount in by_year[previous])
        current_total = sum(amount for _, amount in by_year[current])
        ranked = sorted(by_year[current], key=lambda r: (-r[1], r[0]))
        leader, leader_receipts = ranked[0]
        scale = int(rows[0][3].strip().replace('$', '').replace(',', ''))
        answer = {
            "combined_corn_receipts_usd": int(round(current_total * scale)),
            "leading_corn_receipts_state": leader,
            "leading_state_corn_receipts_usd": int(round(leader_receipts * scale)),
            "leading_state_receipts_share_pct": round(leader_receipts / current_total * 100, 2),
            "combined_corn_receipts_change_pct": round((current_total / prior_total - 1) * 100, 2),
        }
        national = con.execute("""
            SELECT f.Amount FROM fact_farm_income_annual f
            JOIN dim_ers_indicator d ON f.artificialKey = d.indicator_code
            WHERE f.State = 'US' AND f.Year = ?
              AND d.indicator_part1 = 'Corn' AND d.indicator_part2 = 'All'
              AND lower(d.indicator_description) LIKE 'cash receipts value,%'
        """, [current]).fetchall()
        assert len(national) == 1 and national[0][0] > current_total
        naive = {
            "combined_corn_receipts_usd": int(round(current_total)),
            "leading_state_corn_receipts_usd": int(round(leader_receipts)),
            "leading_state_receipts_share_pct": round(leader_receipts / national[0][0] * 100, 2),
            "combined_corn_receipts_change_pct": round((current_total - prior_total) / current_total * 100, 2),
        }
    fingerprints = {}
    for field, correct in answer.items():
        wrong = naive.get(field)
        assert wrong is None or wrong != correct
        fingerprints[field] = {"correct": correct, "naive": wrong,
                               "tol": 0.01 if field.endswith("pct") else 0,
                               "context": "percent" if field.endswith("pct") else "US dollars" if field.endswith("usd") else "state name"}
    return {"task_id": Path(__file__).resolve().parents[1].name,
            "answer": answer, "fingerprints": fingerprints,
            "cross_check": {"state_year_rows": len(rows), "prior_receipts_usd": int(round(prior_total * scale)),
                            "national_corn_receipts_usd": int(round(national[0][0] * scale)),
                            "state_receipts_usd": {state: int(round(value * scale)) for state, value in ranked}}}


if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True))
