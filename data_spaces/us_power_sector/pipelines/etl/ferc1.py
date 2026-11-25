from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, raw_dir, tables_dir, fetch_with_retry,
    record_slice, log_decision, log_bootstrap, already_ok,
    sha16_file, stream_to_file,
)

LAYER = "utility_finance"
SOURCE_ID = "ferc_form1_finance"
PUDL_BASE = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/"

PUDL_TABLES = {
    "out_ferc1__yearly_steam_plants_sched402":          "fact_ferc1_steam_plant_operations",
    "out_ferc1__yearly_steam_plants_fuel_by_plant_sched402": "fact_ferc1_fuel_by_plant",
    "out_ferc1__yearly_income_statements_sched114":     "fact_ferc1_income_statement",
    "out_ferc1__yearly_all_plants":                     "fact_ferc1_all_plants",
    "out_pudl__yearly_assn_eia_ferc1_plant_parts":      "bridge_eia_ferc1_plant_parts",
    "core_pudl__assn_ferc1_pudl_utilities":             "dim_utility_ferc1",
}


def download_pudl_parquet(client: httpx.Client, table_stem: str, dest: Path) -> None:
    url = f"{PUDL_BASE}{table_stem}.parquet"
    if not dest.exists():
        stream_to_file(client, url, dest)


def main(start_year: int = 2018, end_year: int = 2024) -> None:
    raw = raw_dir(LAYER, SOURCE_ID)
    headers = {"User-Agent": "datacollect/us_power_sector"}

    log_decision("bootstrap", SOURCE_ID, "third_party_gateway",
                 "using PUDL nightly parquet for FERC1 (FoxPro+XBRL harmonization)")

    overall = {"tables": {}}
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        for stem, out_table in PUDL_TABLES.items():
            slice_key = stem
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {stem}: already ok, skip")
                continue
            try:
                raw_path = raw / f"{stem}.parquet"
                download_pudl_parquet(client, stem, raw_path)

                df = pd.read_parquet(raw_path)
                year_col = None
                for c in ("report_year", "report_year_ferc1", "year"):
                    if c in df.columns:
                        year_col = c
                        break
                if year_col is not None:
                    yr = pd.to_numeric(df[year_col], errors="coerce")
                    mask = yr.between(start_year, end_year)
                    filtered = df[mask].copy()
                else:
                    filtered = df.copy()

                out_dir = tables_dir(LAYER, SOURCE_ID) / out_table
                out_dir.mkdir(parents=True, exist_ok=True)
                if year_col is not None and len(filtered):
                    for y, sub in filtered.groupby(filtered[year_col].astype(int)):
                        part = out_dir / f"year={int(y)}"
                        part.mkdir(parents=True, exist_ok=True)
                        sub.to_parquet(part / "part-0.parquet", compression="zstd", index=False)
                else:
                    filtered.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)

                record_slice(
                    LAYER, SOURCE_ID, slice_key, "ok",
                    raw_bytes=raw_path.stat().st_size,
                    raw_rows=int(len(df)),
                    windowed_rows=int(len(filtered)),
                    sha16=sha16_file(raw_path),
                )
                overall["tables"][out_table] = {
                    "raw_rows": int(len(df)),
                    "windowed_rows": int(len(filtered)),
                }
                print(f"  {stem}: OK  raw={len(df):,}  windowed={len(filtered):,}  -> {out_table}")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             error=str(exc)[:300])
                log_decision("bootstrap", SOURCE_ID, "table_skip",
                             f"{stem}: {exc}")
                print(f"  {stem}: FAIL  {exc}")

    log_bootstrap(SOURCE_ID, "ok" if overall["tables"] else "fail",
                  tables=list(overall["tables"].keys()))
    print(f"\n{SOURCE_ID}: {len(overall['tables'])} tables ingested")


if __name__ == "__main__":
    main()
