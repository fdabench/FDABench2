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

LAYER = "generator"
SOURCE_ID = "eia860_annual"

URL_CURRENT = "https://www.eia.gov/electricity/data/eia860/xls/eia860{year}.zip"
URL_ARCHIVE = "https://www.eia.gov/electricity/data/eia860/archive/xls/eia860{year}.zip"


def find_header_row(ws, max_scan: int = 6) -> int:
    for i, row in enumerate(ws.iter_rows(max_row=max_scan, values_only=True)):
        first = row[0] if row else None
        if first is None:
            continue
        s = str(first).strip()
        if not s:
            continue
        if len(s) <= 40 and not s.endswith(":"):
            return i
    return 1


def sheet_to_string_df(ws, header_row_idx: int) -> pd.DataFrame:
    rows = list(ws.iter_rows(values_only=True))
    if not rows or len(rows) <= header_row_idx + 1:
        return pd.DataFrame()
    raw_header = rows[header_row_idx]
    headers: list[str] = []
    seen: dict[str, int] = {}
    for i, c in enumerate(raw_header):
        base = re.sub(r"\s+", " ", str(c)).strip() if c is not None else ""
        if not base:
            base = f"col_{i}"
        if base in seen:
            seen[base] += 1
            headers.append(f"{base}__{seen[base]}")
        else:
            seen[base] = 0
            headers.append(base)
    body = rows[header_row_idx + 1:]
    while body and all(c is None or str(c).strip() == "" for c in body[-1]):
        body.pop()
    width = len(headers)
    cleaned = [["" if v is None else str(v) for v in (r + (None,) * (width - len(r)))[:width]]
               for r in body]
    return pd.DataFrame(cleaned, columns=headers)


def find_in_zip(zip_path: Path, pattern: str) -> str | None:
    pat = pattern.lower()
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            if pat in name.lower() and name.lower().endswith(".xlsx"):
                return name
    return None


def extract_member(zip_path: Path, member: str, dest_dir: Path) -> Path:
    out = dest_dir / member.replace("/", "_")
    if not out.exists():
        with zipfile.ZipFile(zip_path) as zf:
            with zf.open(member) as src, out.open("wb") as dst:
                dst.write(src.read())
    return out


def load_workbook_to_dfs(xlsx_path: Path) -> dict[str, pd.DataFrame]:
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    out: dict[str, pd.DataFrame] = {}
    for sheet in wb.sheetnames:
        ws = wb[sheet]
        hdr = find_header_row(ws)
        df = sheet_to_string_df(ws, hdr)
        if not df.empty:
            out[sheet] = df
    wb.close()
    return out


def write_partition(df: pd.DataFrame, table_name: str, year: int) -> int:
    if df.empty:
        return 0
    out_dir = tables_dir(LAYER, SOURCE_ID) / table_name / f"year={year}"
    out_dir.mkdir(parents=True, exist_ok=True)
    df["report_year"] = year
    df.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)
    return len(df)


def process_year(client: httpx.Client, year: int) -> dict:
    raw = raw_dir(LAYER, SOURCE_ID) / str(year)
    raw.mkdir(parents=True, exist_ok=True)
    zip_path = raw / f"eia860_{year}.zip"

    if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
        last_err = None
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
        if not zip_path.exists() or not zipfile.is_zipfile(zip_path):
            raise RuntimeError(f"no valid ZIP for {year}: {last_err}")

    summary: dict = {"year": year, "rows": {}}

    targets = {
        "utility":   ("1___Utility", "dim_utility_yearly"),
        "plant":     ("2___Plant",   "dim_plant_yearly"),
        "generator": ("3_1_Generator", None),
        "owner":     ("4___Owner",   "dim_owner_yearly"),
        "envassoc":  ("6_1_EnviroAssoc", None),
    }

    for label, (pattern, table_name) in targets.items():
        member = find_in_zip(zip_path, pattern)
        if not member:
            log_decision("bootstrap", SOURCE_ID, "missing_member",
                         f"{year}: pattern {pattern} not in ZIP")
            continue
        xlsx = extract_member(zip_path, member, raw)
        sheets = load_workbook_to_dfs(xlsx)

        if label == "generator":
            for sheet_name, df in sheets.items():
                tag = sheet_name.lower().replace(" ", "_").replace("&", "and")
                df["operational_stage"] = sheet_name
                rows = write_partition(df, f"dim_generator_yearly_{tag}", year)
                summary["rows"][f"generator_{tag}"] = rows
        elif label == "envassoc":
            for sheet_name, df in sheets.items():
                tag = sheet_name.lower().replace(" ", "_").replace("&", "and")
                if "boiler generator" in sheet_name.lower():
                    rows = write_partition(df, "bridge_boiler_generator", year)
                    summary["rows"]["bridge_boiler_generator"] = rows
                    boiler_cols = [c for c in df.columns
                                   if c.lower() in ("utility id", "plant code", "boiler id")]
                    if "Plant Code" in df.columns and "Boiler ID" in df.columns:
                        dim_boiler = df[boiler_cols].drop_duplicates().reset_index(drop=True)
                        rows = write_partition(dim_boiler, "dim_boiler_yearly", year)
                        summary["rows"]["dim_boiler_yearly"] = rows
                else:
                    rows = write_partition(df, f"envassoc_{tag}", year)
                    summary["rows"][f"envassoc_{tag}"] = rows
        else:
            if not sheets:
                continue
            (sheet_name, df) = next(iter(sheets.items()))
            rows = write_partition(df, table_name, year)
            summary["rows"][table_name] = rows

    return summary


def derive_fact_generator_status_event() -> int:
    op_root = tables_dir(LAYER, SOURCE_ID) / "dim_generator_yearly_operable"
    if not op_root.exists():
        return 0
    yearly: dict[int, pd.DataFrame] = {}
    for d in sorted(op_root.glob("year=*")):
        year = int(d.name.split("=")[1])
        files = list(d.glob("*.parquet"))
        if not files:
            continue
        df = pd.read_parquet(files[0])
        df = df.rename(columns={
            "Plant Code": "plant_id_eia",
            "Generator ID": "generator_id",
            "Status": "status",
            "Nameplate Capacity (MW)": "capacity_mw",
        }, errors="ignore")
        keep = [c for c in ("plant_id_eia", "generator_id", "status",
                            "capacity_mw", "report_year") if c in df.columns]
        if not {"plant_id_eia", "generator_id"}.issubset(set(keep)):
            continue
        df = df[keep].copy()
        if "status" not in df.columns:
            df["status"] = ""
        if "capacity_mw" not in df.columns:
            df["capacity_mw"] = ""
        yearly[year] = df

    if len(yearly) < 2:
        return 0
    years_sorted = sorted(yearly)
    events = []
    prev_keys: set[tuple[str, str]] = set()
    prev_df = None
    for year in years_sorted:
        cur = yearly[year]
        cur_keys = set(zip(cur["plant_id_eia"].astype(str),
                           cur["generator_id"].astype(str)))
        if prev_df is not None:
            new_keys = cur_keys - prev_keys
            retired_keys = prev_keys - cur_keys
            for plant, gen in new_keys:
                row = cur[(cur["plant_id_eia"].astype(str) == plant) &
                          (cur["generator_id"].astype(str) == gen)].iloc[0]
                events.append({
                    "plant_id_eia": plant, "generator_id": gen,
                    "report_year": year,
                    "event_type": "NEW",
                    "from_status": "", "to_status": str(row.get("status", "")),
                    "capacity_mw": str(row.get("capacity_mw", "")),
                })
            for plant, gen in retired_keys:
                row = prev_df[(prev_df["plant_id_eia"].astype(str) == plant) &
                              (prev_df["generator_id"].astype(str) == gen)].iloc[0]
                events.append({
                    "plant_id_eia": plant, "generator_id": gen,
                    "report_year": year,
                    "event_type": "RETIRED",
                    "from_status": str(row.get("status", "")), "to_status": "",
                    "capacity_mw": str(row.get("capacity_mw", "")),
                })
            kept = cur_keys & prev_keys
            if kept:
                cur_idx = cur.set_index([cur["plant_id_eia"].astype(str),
                                         cur["generator_id"].astype(str)])
                prev_idx = prev_df.set_index([prev_df["plant_id_eia"].astype(str),
                                              prev_df["generator_id"].astype(str)])
                for k in kept:
                    if k not in cur_idx.index or k not in prev_idx.index:
                        continue
                    cur_status = str(cur_idx.loc[k, "status"]) if "status" in cur_idx.columns else ""
                    prev_status = str(prev_idx.loc[k, "status"]) if "status" in prev_idx.columns else ""
                    if isinstance(cur_status, pd.Series):
                        cur_status = cur_status.iloc[0]
                    if isinstance(prev_status, pd.Series):
                        prev_status = prev_status.iloc[0]
                    if cur_status != prev_status:
                        events.append({
                            "plant_id_eia": k[0], "generator_id": k[1],
                            "report_year": year,
                            "event_type": "STATUS_CHANGE",
                            "from_status": prev_status,
                            "to_status": cur_status,
                            "capacity_mw": "",
                        })
        prev_df = cur
        prev_keys = cur_keys

    if not events:
        return 0
    fact = pd.DataFrame(events)
    out_dir = tables_dir(LAYER, SOURCE_ID) / "fact_generator_status_event"
    out_dir.mkdir(parents=True, exist_ok=True)
    fact.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)
    fact.to_csv(out_dir / "part-0.csv", index=False)
    return len(fact)


def main(start_year: int = 2018, end_year: int = 2024) -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_power_sector"}
    overall: list[dict] = []
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        for year in iter_years(start_year, end_year):
            slice_key = f"yr-{year}"
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {year}: already ok, skip")
                continue
            try:
                summary = process_year(client, year)
                record_slice(LAYER, SOURCE_ID, slice_key, "ok", rows=summary["rows"])
                overall.append(summary)
                print(f"  {year}: OK  {summary['rows']}")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             error=str(exc)[:300])
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{year}: {exc}")
                print(f"  {year}: FAIL  {exc}")

    n_events = derive_fact_generator_status_event()
    print(f"\nfact_generator_status_event: {n_events} events")
    log_bootstrap(SOURCE_ID, "ok" if overall else "fail",
                  years_done=len(overall),
                  status_events=n_events)


if __name__ == "__main__":
    main()
