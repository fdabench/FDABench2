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

LAYER = "production"
SOURCE_ID = "nass_quickstats_annual"
API = "https://quickstats.nass.usda.gov/api/api_GET/"

STATS = ["PRODUCTION", "YIELD", "AREA HARVESTED", "AREA PLANTED", "PRICE RECEIVED"]
AGG_LEVELS = ["NATIONAL", "STATE", "COUNTY"]


def fetch_one(client: httpx.Client, key: str, params: dict) -> list[dict]:
    p = {**params, "key": key, "format": "JSON", "source_desc": "SURVEY"}
    resp = fetch_with_retry(client, "GET", API, params=p)
    if resp.status_code != 200:
        return []
    data = resp.json() if resp.content else {}
    return data.get("data", []) or []


def main(start_year: int = 2022, end_year: int = 2025) -> None:
    key = os.environ.get("NASS_API_KEY", "").strip()
    if not key:
        log_decision("bootstrap", SOURCE_ID, "blocked_no_credential",
                     "NASS_API_KEY env var unset")
        log_bootstrap(SOURCE_ID, "blocked", reason="no_api_key")
        print(f"  {SOURCE_ID}: BLOCKED — NASS_API_KEY unset")
        return

    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=180) as client:
        for year in iter_years(start_year, end_year):
            for commodity in CURATED_COMMODITIES_NASS:
                for stat in STATS:
                    for agg in AGG_LEVELS:
                        slice_key = f"{commodity}-{stat}-{agg}-{year}"
                        if already_ok(LAYER, SOURCE_ID, slice_key):
                            continue
                        try:
                            rows = fetch_one(client, key, {
                                "commodity_desc": commodity,
                                "statisticcat_desc": stat,
                                "agg_level_desc": agg,
                                "year": str(year),
                            })
                            if not rows:
                                continue
                            raw = raw_dir(LAYER, SOURCE_ID) / f"year={year}" / commodity / stat
                            raw.mkdir(parents=True, exist_ok=True)
                            (raw / f"{agg}.json").write_text(json.dumps(rows))
                            df = pd.DataFrame(rows).astype(str)
                            out = (tables_dir(LAYER, SOURCE_ID)
                                   / "fact_nass_annual_production"
                                   / f"year={year}" / commodity / stat)
                            out.mkdir(parents=True, exist_ok=True)
                            df.to_parquet(out / f"{agg}.parquet", compression="zstd", index=False)
                            record_slice(LAYER, SOURCE_ID, slice_key, "ok", rows=len(df))
                            completed.append(slice_key)
                            time.sleep(0.1)
                        except Exception as exc:
                            record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc)[:300])

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail", slices_done=len(completed))
    print(f"  {SOURCE_ID}: {len(completed)} slices done")


if __name__ == "__main__":
    main()
