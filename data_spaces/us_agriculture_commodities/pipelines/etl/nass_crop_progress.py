from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, iter_years,
    CURATED_COMMODITIES_NASS,
)

LAYER = "crop_progress"
SOURCE_ID = "nass_crop_progress_weekly"

API = "https://quickstats.nass.usda.gov/api/api_GET/"


def fetch_year(client: httpx.Client, key: str, year: int, commodity: str) -> list[dict]:
    params = {
        "key": key,
        "source_desc": "SURVEY",
        "sector_desc": "CROPS",
        "group_desc": "FIELD CROPS",
        "commodity_desc": commodity,
        "agg_level_desc": "STATE",
        "year": str(year),
        "format": "JSON",
    }
    rows: list[dict] = []
    for stat in ("PROGRESS", "CONDITION"):
        params["statisticcat_desc"] = stat
        resp = fetch_with_retry(client, "GET", API, params=params)
        if resp.status_code != 200:
            log_decision("bootstrap", SOURCE_ID, "api_error",
                         f"{year}/{commodity}/{stat}: HTTP {resp.status_code}")
            continue
        data = resp.json() if resp.content else {}
        rows.extend(data.get("data", []) or [])
    return rows


def main(start_year: int = 2022, end_year: int = 2026) -> None:
    key = os.environ.get("NASS_API_KEY", "").strip()
    if not key:
        log_decision("bootstrap", SOURCE_ID, "blocked_no_credential",
                     "NASS_API_KEY env var unset; register at "
                     "https://quickstats.nass.usda.gov/api/ and re-run.")
        log_bootstrap(SOURCE_ID, "blocked", reason="no_api_key")
        print(f"  {SOURCE_ID}: BLOCKED — NASS_API_KEY unset")
        return

    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=180) as client:
        for year in iter_years(start_year, end_year):
            for commodity in CURATED_COMMODITIES_NASS:
                slice_key = f"{commodity}-{year}"
                if already_ok(LAYER, SOURCE_ID, slice_key):
                    print(f"  {slice_key}: cached"); continue
                try:
                    rows = fetch_year(client, key, year, commodity)
                    if not rows:
                        continue
                    raw = raw_dir(LAYER, SOURCE_ID) / f"year={year}"
                    raw.mkdir(parents=True, exist_ok=True)
                    (raw / f"{commodity}.json").write_text(json.dumps(rows))
                    df = pd.DataFrame(rows).astype(str)
                    out = tables_dir(LAYER, SOURCE_ID) / "fact_crop_progress_weekly" / f"year={year}"
                    out.mkdir(parents=True, exist_ok=True)
                    out_path = out / f"{commodity}.parquet"
                    df.to_parquet(out_path, compression="zstd", index=False)
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok", rows=len(df))
                    completed.append(slice_key)
                    print(f"  {slice_key}: OK ({len(df)} rows)")
                    time.sleep(0.2)
                except Exception as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc)[:300])
                    print(f"  {slice_key}: FAIL {exc}")

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail",
                  slices_done=len(completed))


if __name__ == "__main__":
    main()
