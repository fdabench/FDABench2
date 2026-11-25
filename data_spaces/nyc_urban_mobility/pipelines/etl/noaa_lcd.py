from __future__ import annotations

import sys
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    iter_months,
    log_bootstrap,
    log_decision,
    month_bounds,
    record_slice,
)

LAYER = "weather"
SOURCE_ID = "noaa_lcd_weather"
ENDPOINT = "https://www.ncei.noaa.gov/access/services/data/v1"
STATIONS = {
    "72505394728": "Central Park (KNYC)",
    "72503014732": "LaGuardia (KLGA)",
    "74486094789": "JFK (KJFK)",
}


def run(start: str, end: str) -> None:
    raw_root = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "lcd"
    raw_root.mkdir(parents=True, exist_ok=True)
    months = list(iter_months(start, end))
    print(f"[{SOURCE_ID}] {len(STATIONS)} stations × {len(months)} months "
          f"= {len(STATIONS) * len(months)} slices", flush=True)

    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"},
                      timeout=120) as client:
        for station, name in STATIONS.items():
            station_dir = raw_root / station
            station_dir.mkdir(exist_ok=True)
            for ym in months:
                slice_key = f"{station}/{ym}"
                if already_ok(LAYER, SOURCE_ID, slice_key):
                    continue
                start_d, end_d = month_bounds(ym)
                params = {
                    "dataset": "local-climatological-data",
                    "stations": station,
                    "startDate": start_d,
                    "endDate": end_d,
                    "format": "csv",
                    "includeStationName": "true",
                    "units": "standard",
                }
                try:
                    resp = fetch_with_retry(client, "GET", ENDPOINT, params=params)
                    resp.raise_for_status()
                    body = resp.content
                    if not body or body.count(b"\n") < 2:
                        record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     reason="empty_or_header_only",
                                     bytes=len(body))
                        log_decision("bootstrap", SOURCE_ID, "slice_skip",
                                     f"{slice_key}: empty response")
                        continue
                    dest = station_dir / f"{ym}.csv"
                    dest.write_bytes(body)
                    rows = body.count(b"\n") - 1
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 station=station, station_name=name,
                                 bytes=len(body), rows=rows)
                except Exception as exc:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
                    log_decision("bootstrap", SOURCE_ID, "slice_skip",
                                 f"{slice_key}: {exc}")
                    print(f"  [{SOURCE_ID} {slice_key}] FAIL {exc}", flush=True)
            print(f"  [{SOURCE_ID}] station {station} ({name}) done", flush=True)

    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "lcd"
    tables_dir.mkdir(parents=True, exist_ok=True)
    coords = {
        "72505394728": ("Central Park (KNYC)", 40.7794, -73.9692, 39.6),
        "72503014732": ("LaGuardia (KLGA)", 40.7794, -73.8803, 21.0),
        "74486094789": ("JFK (KJFK)", 40.6386, -73.7622, 13.0),
    }
    import csv as _csv
    with (tables_dir / "dim_weather_station.csv").open("w", newline="") as fh:
        w = _csv.writer(fh)
        w.writerow(["station_id", "station_name", "latitude", "longitude", "elevation_ft"])
        for sid, (n, lat, lon, elev) in coords.items():
            w.writerow([sid, n, lat, lon, elev])

    log_bootstrap(SOURCE_ID, "completed_run", window=f"{start}..{end}")


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2021-01")
    p.add_argument("--end", default="2025-12")
    args = p.parse_args(argv)
    run(args.start, args.end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
