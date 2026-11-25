from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import httpx

from . import _collect
from . import fluview_delphi as fv

SCENARIO_ROOT = _collect.SCENARIO_ROOT


def pivot_cached_ili() -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / fv.LAYER_ILI / "raw" / fv.SOURCE_ILI
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / fv.LAYER_ILI / "tables" / fv.SOURCE_ILI
    tables_dir.mkdir(parents=True, exist_ok=True)
    pivot_rows = []
    region_years_seen: list[tuple[str, str]] = []
    for path in sorted(raw_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_bytes())
        except Exception as exc:
            print(f"  skip {path.name}: parse error {exc}")
            continue
        if payload.get("result") != 1:
            continue
        for r in payload.get("epidata", []) or []:
            pivot_rows.extend(fv._ili_pivot_row(r))
        region_years_seen.append(tuple(path.stem.split("_")))

    print(f"  cached ILI region-years: {len(region_years_seen)}")
    out_csv = tables_dir / "fact_ili_weekly.csv"
    fieldnames = ["state_code", "mmwr_year", "mmwr_week", "age_group_code",
                  "issue", "lag", "num_ili", "num_patients", "num_providers",
                  "wili", "ili", "source_id"]
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in pivot_rows:
            w.writerow({k: r.get(k) for k in fieldnames})
    print(f"  wrote {len(pivot_rows)} rows → {out_csv.name}")

    try:
        import pandas as pd
        df = pd.DataFrame(pivot_rows, columns=fieldnames).astype("string")
        if not df.empty:
            parquet_root = tables_dir / "fact_ili_weekly_parquet"
            parquet_root.mkdir(parents=True, exist_ok=True)
            for year, sub in df.groupby("mmwr_year"):
                sub.to_parquet(parquet_root / f"year={year}.parquet",
                               compression="zstd", index=False)
    except Exception as exc:
        _collect.log_decision("bootstrap", fv.SOURCE_ILI, "parquet_skip", str(exc))

    _collect.write_last_extracted(fv.SOURCE_ILI)


def main() -> None:
    print("[finalize_fluview] pivot cached ILI ...")
    pivot_cached_ili()
    print("[finalize_fluview] run NREVSS (nat + HHS only) ...")
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    with httpx.Client(headers=headers, timeout=60) as client:
        fv.run_nrevss(client)
    print("[finalize_fluview] done")


if __name__ == "__main__":
    main()
