from __future__ import annotations

import csv
import sys
from io import StringIO
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    log_bootstrap,
    log_decision,
    record_slice,
)

LAYER = "vehicle_license"
SOURCE_ID = "tlc_base_licenses"

ENDPOINTS = {
    "fhv_active_vehicles": "https://data.cityofnewyork.us/resource/8wbx-tsch.csv",
}


def fetch_paginated(url: str, dest: Path, page_size: int = 50000) -> tuple[int, int]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    rows = 0
    bytes_ = 0
    offset = 0
    header_written = False
    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"}) as client, \
         dest.open("w", newline="") as fh_out:
        while True:
            page_url = f"{url}?$limit={page_size}&$offset={offset}"
            resp = fetch_with_retry(client, "GET", page_url)
            resp.raise_for_status()
            text = resp.text
            if not text.strip():
                break
            reader = csv.reader(StringIO(text))
            header = next(reader, None)
            if header is None:
                break
            page_rows = list(reader)
            if not page_rows:
                break
            writer = csv.writer(fh_out)
            if not header_written:
                writer.writerow(header)
                header_written = True
            writer.writerows(page_rows)
            rows += len(page_rows)
            bytes_ += len(text)
            print(f"    page offset={offset} rows={len(page_rows)} cum={rows}", flush=True)
            if len(page_rows) < page_size:
                break
            offset += page_size
    return rows, bytes_


def derive_dim_tlc_base() -> int:
    src = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "socrata" / "fhv_active_vehicles.csv"
    if not src.exists():
        return 0
    seen: dict[str, dict[str, str]] = {}
    with src.open(newline="") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            bn = (r.get("base_number") or "").strip()
            if not bn or bn in seen:
                continue
            seen[bn] = {
                "base_number": bn,
                "base_name": (r.get("base_name") or "").strip(),
                "base_type": (r.get("base_type") or "").strip(),
                "base_address": (r.get("base_address") or "").strip(),
                "base_telephone_number": (r.get("base_telephone_number") or "").strip(),
                "website": (r.get("website") or "").strip(),
            }
    out_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "socrata"
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / "dim_tlc_base.csv"
    fields = ["base_number", "base_name", "base_type", "base_address",
              "base_telephone_number", "website"]
    with dest.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for bn in sorted(seen):
            w.writerow(seen[bn])
    return len(seen)


def main(argv: list[str] | None = None) -> int:
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / "socrata"
    tables_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / "socrata"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    for slug, url in ENDPOINTS.items():
        dest = raw_dir / f"{slug}.csv"
        try:
            rows, bytes_ = fetch_paginated(url, dest)
            record_slice(LAYER, SOURCE_ID, slug, "ok",
                         url=url, rows=rows, bytes=bytes_)
            print(f"  [{SOURCE_ID}] ok {slug} rows={rows:,}", flush=True)
        except Exception as exc:
            record_slice(LAYER, SOURCE_ID, slug, "fail", url=url, error=str(exc))
            log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{slug}: {exc}")
            print(f"  [{SOURCE_ID}] FAIL {slug}: {exc}", flush=True)
    bases = derive_dim_tlc_base()
    print(f"  [{SOURCE_ID}] derived dim_tlc_base.csv ({bases} unique bases)", flush=True)
    log_bootstrap(SOURCE_ID, "completed_run", bases=bases)
    return 0


if __name__ == "__main__":
    sys.exit(main())
