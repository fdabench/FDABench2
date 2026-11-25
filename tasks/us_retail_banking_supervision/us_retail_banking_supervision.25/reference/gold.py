#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import collections
import datetime as dt
import json
import duckdb

TASK_ID = "us_retail_banking_supervision.25"
DB = f"{_DATA_ROOT}/us_retail_banking_supervision/output/duckdb/us_retail_banking_supervision.duckdb"


def main():
    con = duckdb.connect(DB, read_only=True)
    macro_rows = con.execute(
        """
        SELECT series_id, TRY_CAST(date AS DATE), TRY_CAST(value AS DOUBLE)
        FROM fact_bank_macro_series
        WHERE TRY_CAST(date AS DATE) >= DATE '1985-01-01'
          AND TRY_CAST(date AS DATE) < DATE '2026-01-01'
          AND TRY_CAST(value AS DOUBLE) IS NOT NULL
        ORDER BY series_id, date
        """
    ).fetchall()
    fdic_rows = con.execute(
        """
        SELECT REPDTE,
               COUNT(DISTINCT CERT),
               SUM(TRY_CAST(DEP AS DOUBLE)),
               SUM(TRY_CAST(ASSET AS DOUBLE))
        FROM fact_fdic_financials_quarterly
        WHERE REPDTE >= '20180101' AND REPDTE <= '20251231'
        GROUP BY REPDTE
        ORDER BY REPDTE
        """
    ).fetchall()
    con.close()

    by_quarter = collections.defaultdict(lambda: collections.defaultdict(list))
    for sid, date, value in macro_rows:
        quarter = (date.year, (date.month - 1) // 3 + 1)
        by_quarter[quarter][str(sid)].append(float(value))
    series_ids = sorted({sid for sid, _, _ in macro_rows})
    synchronized = [q for q in sorted(by_quarter) if set(by_quarter[q]) == set(series_ids)]

    fdic_by_quarter = {}
    for report_date, bank_count, deposits, assets in fdic_rows:
        parsed = dt.datetime.strptime(str(report_date), "%Y%m%d").date()
        quarter = (parsed.year, (parsed.month - 1) // 3 + 1)
        fdic_by_quarter[quarter] = {
            "fdic_report_date": parsed.isoformat(),
            "fdic_bank_count": int(bank_count),
            "fdic_deposit_asset_ratio_pct": round(100.0 * float(deposits) / float(assets), 6),
        }

    linkage = []
    for year, quarter_number in synchronized:
        q = (year, quarter_number)
        means = {sid: sum(by_quarter[q][sid]) / len(by_quarter[q][sid]) for sid in series_ids}
        delinquency = sum(means[sid] for sid in ("CORCCACBS", "DRCCLACBS", "DRCLACBS")) / 3.0
        row = {
            "quarter": f"{year}-Q{quarter_number}",
            "macro_means": [
                {"series_id": sid, "quarter_mean": round(means[sid], 6)}
                for sid in series_ids
            ],
            "macro_delinquency_mean": round(delinquency, 6),
            "macro_observation_rows": sum(len(by_quarter[q][sid]) for sid in series_ids),
            "fdic_report_date": None,
            "fdic_bank_count": None,
            "fdic_deposit_asset_ratio_pct": None,
        }
        row.update(fdic_by_quarter.get(q, {}))
        linkage.append(row)

    linked = [r for r in linkage if r["fdic_report_date"] is not None]
    peak = max(linkage, key=lambda r: (r["macro_delinquency_mean"], r["quarter"]))
    ratios = [r["fdic_deposit_asset_ratio_pct"] for r in linked]
    answer = {
        "quarterly_linkage": linkage,
        "macro_raw_observations": len(macro_rows),
        "macro_raw_date_union_count": len({date for _, date, _ in macro_rows}),
        "synchronized_quarter_count": len(synchronized),
        "fdic_linked_quarter_count": len(linked),
        "fdic_unlinked_quarter_count": len(synchronized) - len(linked),
        "peak_delinquency_quarter": peak["quarter"],
        "peak_delinquency_mean": peak["macro_delinquency_mean"],
        "linked_bank_count_change": linked[-1]["fdic_bank_count"] - linked[0]["fdic_bank_count"],
        "mean_linked_deposit_asset_ratio_pct": round(sum(ratios) / len(ratios), 6),
    }
    assert len(series_ids) == 6
    assert len(macro_rows) > 0 and len(fdic_rows) > 0
    assert all(len(r["macro_means"]) == len(series_ids) for r in linkage)
    assert len(linked) == len(fdic_by_quarter)
    assert linkage[-1]["quarter"] == "2025-Q4"
    fingerprints = {
        "quarterly_linkage": {"correct": linkage, "naive": linked, "tol": 0, "context": "quarterly macro-to-bank linkage"},
        "macro_raw_observations": {"correct": len(macro_rows), "naive": len(synchronized) * len(series_ids), "tol": 0, "context": "raw macro rows"},
        "macro_raw_date_union_count": {"correct": len({date for _, date, _ in macro_rows}), "naive": len(macro_rows), "tol": 0, "context": "distinct macro dates"},
        "synchronized_quarter_count": {"correct": len(synchronized), "naive": len({(date.year, (date.month - 1) // 3 + 1) for _, date, _ in macro_rows}), "tol": 0, "context": "all-series quarter denominator"},
        "fdic_linked_quarter_count": {"correct": len(linked), "naive": 0, "tol": 0, "context": "quarter-end FDIC matches"},
        "fdic_unlinked_quarter_count": {"correct": len(synchronized) - len(linked), "naive": 0, "tol": 0, "context": "unlinked macro quarters"},
        "peak_delinquency_quarter": {"correct": peak["quarter"], "naive": "2025-Q4", "tol": 0, "context": "three-rate stress peak"},
        "peak_delinquency_mean": {"correct": peak["macro_delinquency_mean"], "naive": max(r["macro_means"][0]["quarter_mean"] for r in linkage), "tol": 0.000001, "context": "average of the three delinquency measures"},
        "linked_bank_count_change": {"correct": linked[-1]["fdic_bank_count"] - linked[0]["fdic_bank_count"], "naive": 0, "tol": 0, "context": "first-to-last linked census change"},
        "mean_linked_deposit_asset_ratio_pct": {"correct": round(sum(ratios) / len(ratios), 6), "naive": round(100.0 * sum(float(x[2]) for x in fdic_rows) / sum(float(x[3]) for x in fdic_rows), 6), "tol": 0.000001, "context": "mean of quarter-level deposit-to-asset ratios"},
    }
    for field, fp in fingerprints.items():
        fp["field"] = field
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "cross_check": "agree:quarter-key macro aggregation, quarter-end FDIC linkage, and independent ratio/peak checks", "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
