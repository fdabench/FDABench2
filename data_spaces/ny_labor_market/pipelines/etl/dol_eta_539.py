from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, stream_to_file, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, iter_weeks_ending_saturday,
    http_client,
)

LAYER = "ui_claims"
SOURCE_ID = "dol_eta_539_weekly"
URL = "https://oui.doleta.gov/unemploy/csv/ar539.csv"

PROGRAM_NAMES = {
    "01": ("Regular UI", False, 1980, 9999),
    "02": ("UCFE (Federal Civilian)", False, 1980, 9999),
    "03": ("UCX (Ex-servicemember)", False, 1980, 9999),
    "04": ("RRB (Railroad)", False, 1980, 9999),
    "05": ("EUC2008", False, 2008, 2013),
    "06": ("EB (Extended Benefits)", False, 1980, 9999),
    "07": ("STC (Short-Time Comp)", False, 1980, 9999),
    "08": ("EUC", False, 2008, 2013),
    "15": ("PEUC (CARES Act)", True, 2020, 2023),
    "17": ("PUA (CARES Act)", True, 2020, 2021),
    "ALL": ("All Programs (ETA 539 headline)", False, 1980, 9999),
}


def bootstrap() -> dict:
    raw_root = raw_dir(LAYER, "dol_eta_539")
    raw = raw_root / "ar539_full.csv"
    tables = tables_dir(LAYER, "dol_eta_539")

    if not raw.exists() or raw.stat().st_size < 1_000_000:
        with http_client() as client:
            n = stream_to_file(client, URL, raw)
        log_decision("bootstrap", SOURCE_ID, "fetched_bulk",
                     f"{n} bytes from {URL}")

    df = pd.read_csv(raw, dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]
    if "st" not in df.columns:
        raise RuntimeError(f"Unexpected schema: {list(df.columns)[:10]}")

    ny = df[df["st"].str.upper() == "NY"].copy()
    ny["rptdate_dt"] = pd.to_datetime(ny["rptdate"], errors="coerce")
    ny = ny[(ny["rptdate_dt"] >= "2018-01-01")
            & (ny["rptdate_dt"] <= "2026-04-30")].copy()
    ny["state_fips"] = "36"
    ny["report_week_ending"] = ny["rptdate_dt"].dt.strftime("%Y-%m-%d")
    ny["program_code"] = "ALL"
    ny = ny.drop(columns=["rptdate_dt"])

    fact_path = tables / "fact_ui_weekly_claims_ny.parquet"
    ny.to_parquet(fact_path, index=False)

    csv_mirror = raw_root / "ar539_ny.csv"
    ny.to_csv(csv_mirror, index=False)

    dim = pd.DataFrame(
        [{"program_code": k, "program_name": v[0],
          "is_covid_program": v[1], "active_start_year": v[2],
          "active_end_year": v[3]}
         for k, v in PROGRAM_NAMES.items()]
    )
    dim_path = tables / "dim_program_code.parquet"
    dim.to_parquet(dim_path, index=False)

    expected = list(iter_weeks_ending_saturday("2018-01-01", "2026-03-31"))
    have = set(ny["report_week_ending"].dropna().astype(str).tolist())
    n_ok = n_missing = 0
    for wk in expected:
        if already_ok(LAYER, SOURCE_ID, wk):
            continue
        if wk in have:
            record_slice(LAYER, SOURCE_ID, wk, "ok",
                         rows=int((ny["report_week_ending"] == wk).sum()))
            n_ok += 1
        else:
            record_slice(LAYER, SOURCE_ID, wk, "missing",
                         reason="no_row_in_bulk")
            n_missing += 1

    log_bootstrap(SOURCE_ID, "ok",
                  rows=int(len(ny)), file_sha=sha16_file(fact_path),
                  expected_weeks=len(expected),
                  ok_weeks=n_ok, missing_weeks=n_missing)
    return {"kind": "module", "rows": int(len(ny)),
            "ok_weeks": n_ok, "missing_weeks": n_missing}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
