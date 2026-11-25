from __future__ import annotations

import csv
import sys
from io import StringIO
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

LAYER = "civic_event"
SOURCE_ID = "nyc_311_requests"
ENDPOINT = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
PAGE_SIZE = 50000

COMPLAINT_TYPES = [
    "Street Condition",
    "Traffic Signal Condition",
    "Street Light Condition",
    "Blocked Driveway",
    "Illegal Parking",
    "Curb Condition",
    "Highway Condition",
    "Street Sign - Damaged",
    "Street Sign - Missing",
    "Sidewalk Condition",
    "Taxi Complaint",
    "For Hire Vehicle Complaint",
    "Bike Rack Condition",
    "Bike/Roller/Skate Chronic",
    "Derelict Vehicles",
    "Derelict Vehicle",
    "Traffic",
    "Abandoned Vehicle",
]


def _quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def fetch_month(client: httpx.Client, ym: str, dest: Path) -> tuple[int, int]:
    start_d, end_d = month_bounds(ym)
    in_list = ", ".join(_quote(c) for c in COMPLAINT_TYPES)
    where = (
        f"created_date >= '{start_d}T00:00:00' "
        f"AND created_date < '{end_d}T23:59:59.999' "
        f"AND complaint_type in ({in_list})"
    )
    rows_total = 0
    bytes_total = 0
    offset = 0
    header_written = False
    with dest.open("w", newline="") as fh_out:
        while True:
            params = {
                "$where": where,
                "$limit": str(PAGE_SIZE),
                "$offset": str(offset),
                "$order": "unique_key",
            }
            resp = fetch_with_retry(client, "GET", ENDPOINT, params=params)
            resp.raise_for_status()
            text = resp.text
            if not text.strip():
                break
            reader = csv.reader(StringIO(text))
            header = next(reader, None)
            if header is None:
                break
            page = list(reader)
            if not page:
                break
            writer = csv.writer(fh_out)
            if not header_written:
                writer.writerow(header)
                header_written = True
            writer.writerows(page)
            rows_total += len(page)
            bytes_total += len(text)
            if len(page) < PAGE_SIZE:
                break
            offset += PAGE_SIZE
    return rows_total, bytes_total


def run(start: str, end: str) -> None:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "nyc_311"
    raw_dir.mkdir(parents=True, exist_ok=True)
    months = list(iter_months(start, end))
    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"},
                      timeout=300) as client:
        for ym in months:
            if already_ok(LAYER, SOURCE_ID, ym):
                continue
            dest = raw_dir / f"{ym}.csv"
            try:
                rows, bytes_ = fetch_month(client, ym, dest)
                record_slice(LAYER, SOURCE_ID, ym, "ok",
                             rows=rows, bytes=bytes_)
                print(f"  [{SOURCE_ID} {ym}] ok rows={rows:,}", flush=True)
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, ym, "fail", error=str(exc))
                log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{ym}: {exc}")
                print(f"  [{SOURCE_ID} {ym}] FAIL {exc}", flush=True)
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
