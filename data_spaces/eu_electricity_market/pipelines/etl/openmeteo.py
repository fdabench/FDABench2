from __future__ import annotations

import argparse
import json
from pathlib import Path

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from _collect import (
    COUNTRIES,
    SCENARIO_ROOT,
    already_ok,
    country_index,
    fetch_with_retry,
    iter_years,
    log_bootstrap,
    log_decision,
    record_slice,
    sha16,
    write_bytes_atomic,
)

BASE = "https://archive-api.open-meteo.com/v1/era5"
SOURCE_ID = "openmeteo_era5"
LAYER = "weather"

HOURLY_VARS = [
    "temperature_2m",
    "wind_speed_10m",
    "wind_speed_100m",
    "shortwave_radiation",
    "precipitation",
]


def _raw_dir() -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "openmeteo"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _tables_dir() -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "openmeteo"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _year_window(year: int, start_window: str, end_window: str) -> tuple[str, str] | None:
    sy, sm = int(start_window[:4]), int(start_window[5:7])
    ey, em = int(end_window[:4]), int(end_window[5:7])
    if year < sy or year > ey:
        return None
    start_d = f"{year:04d}-01-01"
    end_d = f"{year:04d}-12-31"
    if year == sy:
        start_d = f"{sy:04d}-{sm:02d}-01"
    if year == ey:
        from calendar import monthrange
        last = monthrange(ey, em)[1]
        end_d = f"{ey:04d}-{em:02d}-{last:02d}"
    return start_d, end_d


def _fetch_year(client: httpx.Client, c: dict, year: int, start_window: str, end_window: str) -> pd.DataFrame | None:
    bounds = _year_window(year, start_window, end_window)
    if bounds is None:
        return None
    start_d, end_d = bounds
    cap_name, lat, lon = c["capital"]
    station_id = f"{c['iso2']}-CAP"
    slice_key = f"{station_id}__{year}"
    if already_ok(LAYER, SOURCE_ID, slice_key):
        return None

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_d,
        "end_date": end_d,
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "UTC",
    }
    try:
        resp = fetch_with_retry(client, "GET", BASE, params=params)
    except Exception as exc:
        record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
        log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slice_key}: {exc}")
        return None

    if resp.status_code != 200:
        record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                     http=resp.status_code, body=resp.text[:200])
        return None

    raw_path = _raw_dir() / f"{station_id}__{year}.json"
    write_bytes_atomic(raw_path, resp.content)

    try:
        payload = resp.json()
    except json.JSONDecodeError as exc:
        record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=f"json_decode: {exc}")
        return None

    record_slice(
        LAYER, SOURCE_ID, slice_key, "ok",
        bytes=len(resp.content),
        sha16=sha16(resp.content),
        elevation=payload.get("elevation"),
        latitude_resp=payload.get("latitude"),
        longitude_resp=payload.get("longitude"),
    )

    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    if not times:
        return None
    df = pd.DataFrame({
        "weather_station_id": station_id,
        "country_iso2": c["iso2"],
        "ts_utc": [t.replace("T", "T") + ":00Z" if len(t) == 16 else t for t in times],
    })
    for v in HOURLY_VARS:
        df[v] = hourly.get(v) or [None] * len(times)
    return df


def run(start_window: str, end_window: str, countries: list[dict]) -> int:
    rows_total = 0
    with httpx.Client(headers={"User-Agent": "archive-eu_electricity_market/1.0"}) as client:
        for c in countries:
            year_dfs: list[pd.DataFrame] = []
            sy = int(start_window[:4])
            ey = int(end_window[:4])
            for year in range(sy, ey + 1):
                df = _fetch_year(client, c, year, start_window, end_window)
                if df is not None and not df.empty:
                    year_dfs.append(df)
            if year_dfs:
                full = pd.concat(year_dfs, ignore_index=True)
                full["year"] = full["ts_utc"].str.slice(0, 4)
                base = _tables_dir() / c["iso2"]
                base.mkdir(parents=True, exist_ok=True)
                table = pa.Table.from_pandas(full, preserve_index=False)
                pq.write_to_dataset(
                    table,
                    root_path=str(base),
                    partition_cols=["year"],
                    compression="zstd",
                    compression_level=3,
                )
                rows_total += len(full)
    log_bootstrap(SOURCE_ID, "completed", rows=rows_total)
    return rows_total


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2023-04")
    p.add_argument("--end", default="2026-03")
    p.add_argument("--countries", default="")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    cidx = country_index()
    if args.countries:
        countries = [cidx[s.strip().upper()] for s in args.countries.split(",") if s.strip()]
    else:
        countries = list(COUNTRIES)
    rows = run(args.start, args.end, countries)
    print(f"openmeteo: {rows:,} hourly rows written")


if __name__ == "__main__":
    main()
