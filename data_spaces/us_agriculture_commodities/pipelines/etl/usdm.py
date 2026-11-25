from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, iter_years,
)

LAYER = "drought"
SOURCE_ID = "us_drought_monitor_weekly"

API = ("https://usdmdataservices.unl.edu/api/StateStatistics/"
       "GetDroughtSeverityStatisticsByAreaPercent"
       "?aoi={fips}&startdate={start}&enddate={end}&statisticsType=1")

STATE_FIPS = [f"{i:02d}" for i in [
    1, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
    25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42,
    44, 45, 46, 47, 48, 49, 50, 51, 53, 54, 55, 56, 2, 72,
]]


def fetch_state_year(client: httpx.Client, fips: str, year: int) -> list[dict]:
    start = f"1/1/{year}"
    end = f"12/31/{year}"
    url = API.format(fips=fips, start=start, end=end)
    resp = fetch_with_retry(client, "GET", url)
    resp.raise_for_status()
    txt = resp.text.strip()
    if not txt or txt == "[]":
        return []
    if txt.startswith("["):
        try:
            return resp.json() or []
        except Exception:
            return []
    import io as _io, csv as _csv
    reader = _csv.DictReader(_io.StringIO(txt))
    return list(reader)


def main(start_year: int = 2022, end_year: int = 2026) -> None:
    headers = {"User-Agent": "datacollect/us_agriculture_commodities", "Accept": "application/json"}
    completed = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        for year in iter_years(start_year, end_year):
            slice_key = f"yr-{year}"
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {slice_key}: cached"); continue
            year_rows: list[dict] = []
            failed_states = []
            for fips in STATE_FIPS:
                try:
                    data = fetch_state_year(client, fips, year)
                    for r in data:
                        year_rows.append(r)
                    time.sleep(0.05)
                except Exception as exc:
                    failed_states.append(fips)
                    log_decision("bootstrap", SOURCE_ID, "state_skip",
                                 f"{year}/{fips}: {str(exc)[:200]}")

            if not year_rows:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             error=f"no rows for any state; failed={failed_states[:5]}")
                continue

            df = pd.DataFrame(year_rows).astype(str)
            raw = raw_dir(LAYER, SOURCE_ID) / f"year={year}"
            raw.mkdir(parents=True, exist_ok=True)
            (raw / f"usdm_{year}.json").write_text(json.dumps(year_rows))

            out_dir = tables_dir(LAYER, SOURCE_ID) / "fact_drought_weekly_state" / f"year={year}"
            out_dir.mkdir(parents=True, exist_ok=True)
            df.to_parquet(out_dir / "part-0.parquet", compression="zstd", index=False)
            record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                         rows=len(df), states_ok=len(STATE_FIPS) - len(failed_states),
                         states_failed=len(failed_states))
            completed.append(year)
            print(f"  {slice_key}: OK ({len(df)} rows, {len(failed_states)} failed states)")

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail", years=completed)


if __name__ == "__main__":
    main()
