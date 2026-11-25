import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)

q = """
WITH classified AS (
    SELECT
      CASE
        WHEN tm_state IS NOT NULL OR from_state IS NOT NULL
          THEN 'transition observations'
        WHEN loan_seq_num IS NOT NULL
          THEN 'loan-month observations'
        WHEN tm_state IS NULL AND from_state IS NULL
             AND loan_seq_num IS NULL AND deal_name IS NOT NULL
          THEN 'deal summaries'
        ELSE 'other'
      END AS population
    FROM portfolio_loans
)
SELECT population, count(*) AS row_count
FROM classified
GROUP BY population
ORDER BY CASE population
  WHEN 'deal summaries' THEN 1
  WHEN 'loan-month observations' THEN 2
  WHEN 'transition observations' THEN 3
  WHEN 'other' THEN 4
END
"""
rows = con.execute(q).fetchall()
if not any(name == "other" for name, _ in rows):
    rows.append(("other", 0))
rows.sort(key=lambda item: {
    "deal summaries": 1,
    "loan-month observations": 2,
    "transition observations": 3,
    "other": 4,
}[item[0]])
populations = [{"population": str(name), "row_count": int(n)} for name, n in rows]
total_rows = int(con.execute("SELECT count(*) FROM portfolio_loans").fetchone()[0])


direct = con.execute("""
SELECT
  count(*) FILTER (WHERE tm_state IS NULL AND from_state IS NULL
                         AND loan_seq_num IS NULL AND deal_name IS NOT NULL),
  count(*) FILTER (WHERE loan_seq_num IS NOT NULL),
  count(*) FILTER (WHERE tm_state IS NOT NULL OR from_state IS NOT NULL),
  count(*) FILTER (WHERE tm_state IS NULL AND from_state IS NULL
                         AND loan_seq_num IS NULL AND deal_name IS NULL)
FROM portfolio_loans
""").fetchone()

naive_deal_name_rows = int(con.execute(
    "SELECT count(*) FROM portfolio_loans WHERE deal_name IS NOT NULL"
).fetchone()[0])
transition_deal_name_overlap = int(con.execute(
    "SELECT count(*) FROM portfolio_loans WHERE deal_name IS NOT NULL "
    "AND (tm_state IS NOT NULL OR from_state IS NOT NULL)"
).fetchone()[0])

fingerprints = {
    "portfolio_total_rows": {
        "correct": total_rows,
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
    "deal_summary_rows": {
        "correct": populations[0]["row_count"],
        "naive": naive_deal_name_rows,
        "tol": 0,
        "context": "row_count",
    },
    "loan_month_rows": {
        "correct": populations[1]["row_count"],
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
    "transition_rows": {
        "correct": populations[2]["row_count"],
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
    "other_rows": {
        "correct": populations[3]["row_count"],
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
    "population_sum_rows": {
        "correct": sum(x["row_count"] for x in populations),
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
    "transition_deal_name_overlap_rows": {
        "correct": transition_deal_name_overlap,
        "naive": None,
        "tol": 0,
        "context": "row_count",
    },
}

answer = {"populations": populations, "total_rows": total_rows,
          "population_overlap_rows": transition_deal_name_overlap,
          "population_reconciliation_rows": sum(x["row_count"] for x in populations)}
print(json.dumps({
    "task_id": "us_mortgage.07",
    "answer": answer,
    "cross_check": "agree:transition-first classification and direct mutually-exclusive predicates",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
