"""Runtime payment-mix gold core for NYC-R1-05 replacement instances."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
from pathlib import Path

import duckdb

ROOT = Path(f"{_DATA_ROOT}/nyc_urban_mobility")
DB = ROOT / "output/duckdb/nyc_urban_mobility.duckdb"
LABELS = {
    0: "Flex Fare",
    1: "Credit card",
    2: "Cash",
    3: "No charge",
    4: "Dispute",
    5: "Unknown",
    None: "Missing",
}


def payment_mix(period, vendor_id):
    """Compute the instance-one payment outcome contract for one yellow file/vendor slice."""
    path = ROOT / f"output/datasets/trip_event/raw/yellow/yellow_tripdata_{period}.parquet"
    with duckdb.connect(str(DB), read_only=True) as con:
        rows = con.execute(
            "SELECT payment_type, COUNT(*) FROM read_parquet(?) "
            "WHERE VendorID=? GROUP BY payment_type ORDER BY payment_type",
            [str(path), int(vendor_id)],
        ).fetchall()
        counts = {None if code is None else int(code): int(n) for code, n in rows}
        assert counts, "requested file/vendor slice is empty"
        assert set(counts) <= set(LABELS), "unmapped payment code"
        total = sum(counts.values())
        outcomes = [
            {"outcome": LABELS[code], "trip_count": counts[code]}
            for code in sorted(counts, key=lambda code: (code is None, code))
        ]
        non_credit = sum(counts.get(code, 0) for code in (2, 3, 4, 5))
        direct_total, direct_non_credit = con.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE payment_type IN (2,3,4,5)) "
            "FROM read_parquet(?) WHERE VendorID=?",
            [str(path), int(vendor_id)],
        ).fetchone()
    assert int(direct_total) == total
    assert int(direct_non_credit) == non_credit
    assert total == sum(row["trip_count"] for row in outcomes)
    answer = {
        "total_trips": total,
        "category_count": len(outcomes),
        "payment_outcomes": outcomes,
        "non_credit_trips": non_credit,
    }
    fingerprints = {
        "total_trips": {
            "correct": total,
            "naive": total - counts.get(0, 0),
            "tol": 0,
            "context": "complete yellow file/vendor slice",
        },
        "category_count": {
            "correct": len(outcomes),
            "naive": len([code for code in counts if code not in (0, None)]),
            "tol": 0,
            "context": "payment outcomes after retaining code zero",
        },
        "flex_fare_trips": {
            "correct": counts.get(0, 0),
            "naive": 0,
            "tol": 0,
            "context": "payment code mapping",
        },
        "non_credit_trips": {
            "correct": non_credit,
            "naive": total - counts.get(1, 0),
            "tol": 0,
            "context": "separate non-credit outcomes",
        },
        "payment_outcomes": {
            "correct": outcomes,
            "naive": [
                {"outcome": LABELS[code], "trip_count": counts[code]}
                for code in sorted(counts, key=lambda code: (code is None, code))
                if code not in (0, None)
            ],
            "tol": 0,
            "context": "source payment-code order",
        },
    }
    return {
        "answer": answer,
        "cross_check": "agree:file-level payment counts and direct trip/non-credit totals",
        "fingerprints": fingerprints,
    }
