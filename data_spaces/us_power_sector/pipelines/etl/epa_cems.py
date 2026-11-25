from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, raw_dir, tables_dir, fetch_with_retry,
    record_slice, log_decision, log_bootstrap, already_ok,
    sha16_file, stream_to_file, iter_years,
)

LAYER = "emissions"
SOURCE_ID = "epa_cems_hourly"
PUDL_BASE = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/"

CEMS_PARQUET = "core_epacems__hourly_emissions.parquet"
BRIDGE_TABLES = {
    "core_epa__assn_eia_epacamd": "bridge_eia_camd_basic",
    "core_epa__assn_eia_epacamd_subplant_ids": "bridge_eia_camd_subplant",
}


def main(start_year: int = 2018, end_year: int = 2025) -> None:
    raw = raw_dir(LAYER, SOURCE_ID)
    tables = tables_dir(LAYER, SOURCE_ID)
    headers = {"User-Agent": "datacollect/us_power_sector"}

    log_decision("bootstrap", SOURCE_ID, "third_party_gateway",
                 "using PUDL nightly parquet for EPA CEMS (single 4.76GB file)")

    with httpx.Client(headers=headers, follow_redirects=True) as client:
        for stem, out_name in BRIDGE_TABLES.items():
            slice_key = stem
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {stem}: cached, skip")
                continue
            try:
                raw_path = raw / f"{stem}.parquet"
                stream_to_file(client, f"{PUDL_BASE}{stem}.parquet", raw_path)
                df = pd.read_parquet(raw_path)
                out_dir = tables / out_name
                out_dir.mkdir(parents=True, exist_ok=True)
                df.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             rows=int(len(df)),
                             bytes=raw_path.stat().st_size,
                             sha16=sha16_file(raw_path))
                print(f"  {stem}: OK  rows={len(df):,}")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             error=str(exc)[:300])
                print(f"  {stem}: FAIL  {exc}")

        slice_key = "hourly_emissions"
        if already_ok(LAYER, SOURCE_ID, slice_key):
            print(f"  hourly_emissions: cached, skip")
            return

        cems_raw = raw / CEMS_PARQUET
        cems_url = f"{PUDL_BASE}{CEMS_PARQUET}"
        if not cems_raw.exists() or cems_raw.stat().st_size < 1_000_000_000:
            print(f"  downloading {CEMS_PARQUET} (~4.76 GB) ...")
            stream_to_file(client, cems_url, cems_raw, chunk_size=4 * 1024 * 1024)
            print(f"  downloaded: {cems_raw.stat().st_size / 1e9:.2f} GB")

        pf = pq.ParquetFile(cems_raw)
        schema_names = pf.schema_arrow.names
        year_col_candidates = [c for c in ("year", "report_year", "operating_datetime_utc") if c in schema_names]
        print(f"  schema cols: {schema_names[:8]}... (total {len(schema_names)})")

        import pyarrow.dataset as ds
        dataset = ds.dataset(str(cems_raw), format="parquet")

        if "year" in schema_names:
            year_filter = (ds.field("year") >= start_year) & (ds.field("year") <= end_year)
        elif "report_year" in schema_names:
            year_filter = (ds.field("report_year") >= start_year) & (ds.field("report_year") <= end_year)
        else:
            year_filter = None

        per_year_counts: dict[int, int] = {}
        out_root = tables / "fact_cems_hourly_emissions"
        out_root.mkdir(parents=True, exist_ok=True)

        for year in iter_years(start_year, end_year):
            if "year" in schema_names:
                yf = ds.field("year") == year
            elif "report_year" in schema_names:
                yf = ds.field("report_year") == year
            else:
                from datetime import datetime, timezone
                yf = (
                    (ds.field("operating_datetime_utc") >= pa.scalar(datetime(year, 1, 1, tzinfo=timezone.utc))) &
                    (ds.field("operating_datetime_utc") < pa.scalar(datetime(year + 1, 1, 1, tzinfo=timezone.utc)))
                )
            tbl = dataset.to_table(filter=yf)
            n = tbl.num_rows
            per_year_counts[year] = n
            year_dir = out_root / f"year={year}"
            year_dir.mkdir(parents=True, exist_ok=True)
            pq.write_table(tbl, year_dir / "part-0.parquet", compression="zstd")
            print(f"    year={year}: {n:,} rows")

        record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                     raw_bytes=cems_raw.stat().st_size,
                     per_year_rows=per_year_counts,
                     total_rows=sum(per_year_counts.values()))
        log_bootstrap(SOURCE_ID, "ok",
                      total_hourly_rows=sum(per_year_counts.values()),
                      bridges=list(BRIDGE_TABLES.values()))
        print(f"\n{SOURCE_ID}: {sum(per_year_counts.values()):,} hourly rows across {len(per_year_counts)} years")


if __name__ == "__main__":
    main()
