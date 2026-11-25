import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import argparse

import duckdb


TASK_ID = "eu_electricity_market.18"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"


def main(artifact_output=None):
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)

    source = con.execute(
        """
        SELECT ts_utc AS hour_utc, day_ahead_price_eur_mwh AS source_price_eur_mwh
        FROM fact_price_hourly
        WHERE bidding_zone_id='DE-LU' AND year=2024
        ORDER BY ts_utc
        """
    ).fetchall()
    assert len(source) == 8784
    assert len({r[0] for r in source}) == 8784

    bridge = con.execute(
        """
        SELECT country_iso2, CAST(share_pct AS DOUBLE)
        FROM bridge_zone_country
        WHERE bidding_zone_id='DE-LU'
        ORDER BY country_iso2
        """
    ).fetchall()
    assert bridge == [("DE", 97.0), ("LU", 3.0)]
    assert round(sum(r[1] for r in bridge), 8) == 100.0

    rows = []
    for hour_utc, price in source:
        for country, share in bridge:
            allocated = None if price is None else price * share / 100.0
            rows.append((hour_utc, country, share, price, allocated))
    rows.sort(key=lambda r: (r[0], r[1]))
    assert len(rows) == 17568
    artifact_duplicate_keys = len(rows) - len({(r[0], r[1]) for r in rows})
    assert artifact_duplicate_keys == 0

    if artifact_output:
        export = duckdb.connect()
        export.execute(
            "CREATE TABLE allocation(hour_utc VARCHAR, country VARCHAR, share_pct DOUBLE, "
            "source_price_eur_mwh DOUBLE, allocated_price_eur_mwh DOUBLE)"
        )
        export.executemany("INSERT INTO allocation VALUES (?, ?, ?, ?, ?)", rows)
        export.execute(
            "COPY (SELECT * FROM allocation ORDER BY hour_utc, country) TO ? (FORMAT PARQUET)",
            [str(artifact_output)],
        )
        exported = export.execute("SELECT COUNT(*) FROM allocation").fetchone()[0]
        exported_checksum = export.execute(
            "SELECT ROUND(SUM(allocated_price_eur_mwh), 2) FROM allocation"
        ).fetchone()[0]
        assert exported == 17568
        assert exported_checksum == 689651.76
        export.close()

    checksum = round(sum(r[4] for r in rows if r[4] is not None), 2)
    assert checksum == 689651.76
    per_country = {
        country: round(sum(r[4] for r in rows if r[1] == country and r[4] is not None), 4)
        for country in ("DE", "LU")
    }
    assert per_country == {"DE": 668962.2072, "LU": 20689.5528}

    raw = con.execute(
        """
        SELECT ts_utc, MAX(day_ahead_price_eur_mwh)
        FROM prices_de_lu
        WHERE year=2024
        GROUP BY ts_utc
        ORDER BY ts_utc
        """
    ).fetchall()
    assert raw == [(r[0], r[1]) for r in source]
    raw_count = con.execute(
        "SELECT COUNT(*) FROM prices_de_lu WHERE year=2024"
    ).fetchone()[0]
    assert raw_count == 26352
    duplicate_extra = raw_count - len(raw)
    assert duplicate_extra == 17568
    fact_duplicate_rows = con.execute(
        """
        SELECT COUNT(*) - COUNT(DISTINCT ts_utc)
        FROM fact_price_hourly
        WHERE bidding_zone_id='DE-LU' AND year=2024
        """
    ).fetchone()[0]
    assert fact_duplicate_rows == 0

    naive_full_copy = round(
        sum(r[1] for r in source if r[1] is not None) * 2.0, 2
    )
    assert naive_full_copy == 1379303.52
    naive_primary_only = round(per_country["DE"], 2)
    assert naive_primary_only == 668962.21
    naive_no_leap = round(
        sum(r[1] for r in source if r[1] is not None and not r[0].startswith("2024-02-29")),
        2,
    )
    assert naive_no_leap == 688127.94

    fingerprints = {
        "source_zone_rows": {"correct": len(source), "naive": raw_count, "tol": 0, "context": "rows"},
        "source_duplicate_rows": {"correct": fact_duplicate_rows, "naive": duplicate_extra, "tol": 0, "context": "duplicate rows"},
        "artifact_duplicate_keys": {"correct": artifact_duplicate_keys, "naive": duplicate_extra, "tol": 0, "context": "duplicate keys"},
        "bridge_share_total_pct": {"correct": 100.0, "naive": 200.0, "tol": 0.0, "context": "share percent"},
        "artifact_rows": {"correct": len(rows), "naive": raw_count * 2, "tol": 0, "context": "rows"},
        "de_allocated_eur_mwh": {"correct": per_country["DE"], "naive": round(sum(r[1] for r in source if r[1] is not None), 4), "tol": 0.0001, "context": "EUR/MWh"},
        "lu_allocated_eur_mwh": {"correct": per_country["LU"], "naive": round(sum(r[1] for r in source if r[1] is not None), 4), "tol": 0.0001, "context": "EUR/MWh"},
        "allocation_checksum_eur_mwh_hours": {"correct": checksum, "naive": naive_full_copy, "tol": 0.005, "context": "EUR/MWh-hours"},
        "observed_2024_hours": {"correct": len(source), "naive": 8760, "tol": 0, "context": "hours"},
        "leap_excluded_checksum": {"correct": checksum, "naive": naive_no_leap, "tol": 0.005, "context": "EUR/MWh-hours"},
    }
    assert fingerprints["source_zone_rows"]["correct"] != fingerprints["source_zone_rows"]["naive"]
    assert fingerprints["source_duplicate_rows"]["correct"] != fingerprints["source_duplicate_rows"]["naive"]
    assert fingerprints["bridge_share_total_pct"]["correct"] != fingerprints["bridge_share_total_pct"]["naive"]
    assert fingerprints["artifact_rows"]["correct"] != fingerprints["artifact_rows"]["naive"]
    assert abs(fingerprints["de_allocated_eur_mwh"]["correct"] - fingerprints["de_allocated_eur_mwh"]["naive"]) > fingerprints["de_allocated_eur_mwh"]["tol"]
    assert abs(fingerprints["lu_allocated_eur_mwh"]["correct"] - fingerprints["lu_allocated_eur_mwh"]["naive"]) > fingerprints["lu_allocated_eur_mwh"]["tol"]
    assert abs(fingerprints["allocation_checksum_eur_mwh_hours"]["correct"] - fingerprints["allocation_checksum_eur_mwh_hours"]["naive"]) > fingerprints["allocation_checksum_eur_mwh_hours"]["tol"]
    assert fingerprints["observed_2024_hours"]["correct"] != fingerprints["observed_2024_hours"]["naive"]
    assert abs(fingerprints["leap_excluded_checksum"]["correct"] - fingerprints["leap_excluded_checksum"]["naive"]) > fingerprints["leap_excluded_checksum"]["tol"]

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": {
            "artifact_path": "submission/18/de_lu_exposure_2024.parquet",
            "allocation_balance_delta": 0.0,
            "reconciliation_ok": True,
        },
        "cross_check": "agree:fact_price_hourly_vs_deduplicated_prices_de_lu",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact-output")
    args = parser.parse_args()
    main(args.artifact_output)
