from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import httpx
import openpyxl
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, raw_dir, tables_dir, fetch_with_retry,
    record_slice, log_decision, log_bootstrap, already_ok,
    sha16_file, stream_to_file, iter_years,
)

LAYER_GEN = "generation"
LAYER_FUEL = "fuel_consumption"
SOURCE_ID = "eia923_monthly"

URL_CURRENT = "https://www.eia.gov/electricity/data/eia923/xls/f923_{year}.zip"
URL_ARCHIVE = "https://www.eia.gov/electricity/data/eia923/archive/xls/f923_{year}.zip"

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]


def find_header_row(ws, max_scan: int = 10) -> int:
    for i, row in enumerate(ws.iter_rows(max_row=max_scan, values_only=True)):
        for cell in row:
            if cell is None:
                continue
            s = str(cell).strip().lower()
            if s in ("plant id", "year", "plant id "):
                return i
    return 5


def sheet_to_string_df(ws, header_row_idx: int) -> pd.DataFrame:
    rows = list(ws.iter_rows(values_only=True))
    if not rows or len(rows) <= header_row_idx + 1:
        return pd.DataFrame()
    raw_header = rows[header_row_idx]
    headers: list[str] = []
    seen: dict[str, int] = {}
    for i, c in enumerate(raw_header):
        if c is None or str(c).strip() == "":
            base = f"col_{i}"
        else:
            base = re.sub(r"\s+", " ", str(c)).strip()
        if base in seen:
            seen[base] += 1
            headers.append(f"{base}__{seen[base]}")
        else:
            seen[base] = 0
            headers.append(base)
    body = rows[header_row_idx + 1:]
    while body and all(c is None or str(c).strip() == "" for c in body[-1]):
        body.pop()
    if not body:
        return pd.DataFrame(columns=headers)
    width = len(headers)
    cleaned = []
    for r in body:
        if len(r) < width:
            r = r + (None,) * (width - len(r))
        cleaned.append(["" if v is None else str(v) for v in r[:width]])
    return pd.DataFrame(cleaned, columns=headers)


def melt_monthly_wide(
    df: pd.DataFrame,
    id_cols: list[str],
    measure_prefixes: dict[str, str],
    report_year: int,
) -> pd.DataFrame:
    long_frames = []
    for month_idx, month_name in enumerate(MONTH_NAMES, start=1):
        cols_this_month = {}
        for src_prefix, out_name in measure_prefixes.items():
            target = f"{src_prefix} {month_name}"
            if target in df.columns:
                cols_this_month[out_name] = target
        if not cols_this_month:
            continue
        slim_id_cols = [c for c in id_cols if c in df.columns]
        slim = df[slim_id_cols + list(cols_this_month.values())].copy()
        rename_map = {v: k for k, v in cols_this_month.items()}
        slim = slim.rename(columns=rename_map)
        slim["report_year"] = report_year
        slim["report_month"] = month_idx
        long_frames.append(slim)
    if not long_frames:
        return pd.DataFrame()
    return pd.concat(long_frames, ignore_index=True)


def find_main_workbook(zip_path: Path) -> str | None:
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            if "Schedules_2_3_4_5" in name and name.lower().endswith(".xlsx"):
                return name
    return None


def find_sheet(wb, candidates: list[str]) -> str | None:
    for cand in candidates:
        for s in wb.sheetnames:
            if cand.lower() in s.lower():
                return s
    return None


def process_year(client: httpx.Client, year: int) -> dict:
    raw = raw_dir(LAYER_GEN, SOURCE_ID) / str(year)
    raw.mkdir(parents=True, exist_ok=True)
    zip_path = raw / f"f923_{year}.zip"

    if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
        last_err: Exception | None = None
        for url in (URL_CURRENT.format(year=year), URL_ARCHIVE.format(year=year)):
            try:
                if zip_path.exists():
                    zip_path.unlink()
                stream_to_file(client, url, zip_path)
                if zipfile.is_zipfile(zip_path):
                    break
                zip_path.unlink(missing_ok=True)
            except httpx.HTTPError as exc:
                last_err = exc
                continue
        if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
            raise RuntimeError(f"no valid ZIP at archive or current URL for {year}: {last_err}")

    main_in_zip = find_main_workbook(zip_path)
    if not main_in_zip:
        raise RuntimeError(f"no Schedules_2_3_4_5 workbook in zip for {year}")

    extract_to = raw / main_in_zip.replace("/", "_")
    if not extract_to.exists():
        with zipfile.ZipFile(zip_path) as zf:
            with zf.open(main_in_zip) as src, extract_to.open("wb") as dst:
                dst.write(src.read())

    wb = openpyxl.load_workbook(extract_to, read_only=True, data_only=True)

    summary = {"year": year, "rows": {}}

    page1_name = find_sheet(wb, ["Page 1 Generation and Fuel"])
    if page1_name:
        ws = wb[page1_name]
        hdr = find_header_row(ws)
        df1 = sheet_to_string_df(ws, hdr)
        if not df1.empty:
            df1["report_year"] = year
            tbl_raw = tables_dir(LAYER_GEN, SOURCE_ID) / "raw_wide" / "page1_generation" / f"year={year}"
            tbl_raw.mkdir(parents=True, exist_ok=True)
            df1.to_parquet(tbl_raw / "part-0.parquet", compression="zstd", index=False)
            summary["rows"]["page1_raw_wide"] = len(df1)

            id_cols_p1 = ["Plant Id", "Operator Id", "Plant State", "Reported Prime Mover",
                          "Reported Fuel Type Code", "AER Fuel Type Code", "Sector Name",
                          "EIA Sector Number", "NAICS Code", "Census Region", "NERC Region",
                          "Balancing Authority Code", "Combined Heat And Power Plant",
                          "Nuclear Unit Id", "Physical Unit Label"]
            measures_gen = {
                "Netgen": "net_generation_mwh",
                "Elec_MMBtu": "elec_fuel_consumption_mmbtu",
                "Quantity": "fuel_consumed_units",
                "MMBtuPer_Unit": "fuel_mmbtu_per_unit",
                "Tot_MMBtu": "total_fuel_consumption_mmbtu",
                "Elec_Quantity": "fuel_consumed_for_electricity_units",
            }
            long_df = melt_monthly_wide(df1, id_cols_p1, measures_gen, year)
            if not long_df.empty:
                long_df = long_df.rename(columns={
                    "Plant Id": "plant_id_eia",
                    "Reported Prime Mover": "prime_mover_code",
                    "Reported Fuel Type Code": "energy_source_code",
                })
                fact_path = tables_dir(LAYER_GEN, SOURCE_ID) / "fact_eia923_generation" / f"year={year}"
                fact_path.mkdir(parents=True, exist_ok=True)
                long_df.to_parquet(fact_path / "part-0.parquet", compression="zstd", index=False)
                summary["rows"]["fact_generation"] = len(long_df)

                fc_path = tables_dir(LAYER_FUEL, SOURCE_ID) / "fact_eia923_fuel_consumption" / f"year={year}"
                fc_path.mkdir(parents=True, exist_ok=True)
                long_df.to_parquet(fc_path / "part-0.parquet", compression="zstd", index=False)
                summary["rows"]["fact_fuel_consumption"] = len(long_df)

    page3_name = find_sheet(wb, ["Page 3 Boiler Fuel"])
    if page3_name:
        ws = wb[page3_name]
        hdr = find_header_row(ws)
        df3 = sheet_to_string_df(ws, hdr)
        if not df3.empty:
            df3["report_year"] = year
            tbl_raw = tables_dir(LAYER_GEN, SOURCE_ID) / "raw_wide" / "page3_boiler_fuel" / f"year={year}"
            tbl_raw.mkdir(parents=True, exist_ok=True)
            df3.to_parquet(tbl_raw / "part-0.parquet", compression="zstd", index=False)
            summary["rows"]["page3_raw_wide"] = len(df3)

            id_cols_p3 = ["Plant Id", "Plant State", "Boiler Id", "Reported Prime Mover",
                          "Reported Fuel Type Code"]
            measures_b = {
                "Quantity Of Fuel Consumed": "boiler_fuel_consumed_units",
                "Sulfur Content": "sulfur_content_pct",
                "Ash Content": "ash_content_pct",
                "MMBtu Per Unit": "boiler_mmbtu_per_unit",
            }
            long_b = melt_monthly_wide(df3, id_cols_p3, measures_b, year)
            if not long_b.empty:
                long_b = long_b.rename(columns={
                    "Plant Id": "plant_id_eia",
                    "Boiler Id": "boiler_id",
                    "Reported Prime Mover": "prime_mover_code",
                    "Reported Fuel Type Code": "energy_source_code",
                })
                fact_path = tables_dir(LAYER_FUEL, SOURCE_ID) / "fact_eia923_boiler_fuel" / f"year={year}"
                fact_path.mkdir(parents=True, exist_ok=True)
                long_b.to_parquet(fact_path / "part-0.parquet", compression="zstd", index=False)
                summary["rows"]["fact_boiler_fuel"] = len(long_b)

    page5_name = find_sheet(wb, ["Page 5 Fuel Receipts"])
    if page5_name:
        ws = wb[page5_name]
        hdr = find_header_row(ws)
        df5 = sheet_to_string_df(ws, hdr)
        if not df5.empty:
            df5["report_year"] = year
            if "YEAR" in df5.columns:
                df5 = df5.rename(columns={"YEAR": "report_year_src"})
            if "MONTH" in df5.columns:
                df5 = df5.rename(columns={"MONTH": "report_month"})
                df5["report_month"] = pd.to_numeric(df5["report_month"], errors="coerce").astype("Int64")
            if "Plant Id" in df5.columns:
                df5 = df5.rename(columns={"Plant Id": "plant_id_eia"})
            if "ENERGY_SOURCE" in df5.columns:
                df5 = df5.rename(columns={"ENERGY_SOURCE": "energy_source_code"})

            tbl_raw = tables_dir(LAYER_FUEL, SOURCE_ID) / "raw_wide" / "page5_fuel_receipts" / f"year={year}"
            tbl_raw.mkdir(parents=True, exist_ok=True)
            df5.to_parquet(tbl_raw / "part-0.parquet", compression="zstd", index=False)
            summary["rows"]["page5_raw_wide"] = len(df5)

            fact_path = tables_dir(LAYER_FUEL, SOURCE_ID) / "fact_eia923_fuel_receipts" / f"year={year}"
            fact_path.mkdir(parents=True, exist_ok=True)
            df5.to_parquet(fact_path / "part-0.parquet", compression="zstd", index=False)
            summary["rows"]["fact_fuel_receipts"] = len(df5)

    wb.close()
    return summary


def main(start_year: int = 2018, end_year: int = 2025) -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_power_sector"}
    overall_summary: list[dict] = []
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        for year in iter_years(start_year, end_year):
            slice_key = f"yr-{year}"
            if already_ok(LAYER_GEN, SOURCE_ID, slice_key):
                print(f"  {year}: already ok, skip")
                continue
            try:
                summary = process_year(client, year)
                record_slice(
                    LAYER_GEN, SOURCE_ID, slice_key, "ok",
                    rows=summary["rows"],
                )
                overall_summary.append(summary)
                print(f"  {year}: OK  {summary['rows']}")
            except Exception as exc:
                record_slice(LAYER_GEN, SOURCE_ID, slice_key, "fail",
                             error=str(exc)[:300])
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{year}: {exc}")
                print(f"  {year}: FAIL  {exc}")

    log_bootstrap(SOURCE_ID, "ok" if overall_summary else "fail",
                  years_done=len(overall_summary),
                  years=[s["year"] for s in overall_summary])
    print(f"\n{SOURCE_ID}: {len(overall_summary)} years bootstrapped")


if __name__ == "__main__":
    main()
