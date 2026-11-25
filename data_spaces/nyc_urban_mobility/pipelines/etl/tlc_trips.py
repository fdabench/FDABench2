from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import httpx
import pyarrow.parquet as pq

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    iter_months,
    log_bootstrap,
    log_decision,
    record_slice,
    stream_download,
)

LAYER = "trip_event"
TLC_BASE = "https://d37ci6vzurychx.cloudfront.net/trip-data"

CLASSES = {
    "yellow": ("tlc_yellow_trips", "yellow_tripdata", 60),
    "green": ("tlc_green_trips", "green_tripdata", 2),
    "fhv": ("tlc_fhv_trips", "fhv_tripdata", 30),
    "fhvhv": ("tlc_fhvhv_trips", "fhvhv_tripdata", 480),
}


def _rowcount_path(cls: str) -> Path:
    p = SCENARIO_ROOT / "output" / "datasets" / LAYER / "tables" / cls
    p.mkdir(parents=True, exist_ok=True)
    return p / "_rowcounts.csv"


def _append_rowcount(cls: str, ym: str, rows: int, bytes_: int, sha16: str) -> None:
    path = _rowcount_path(cls)
    new = not path.exists()
    with path.open("a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["report_year_month", "rows", "bytes", "sha16"])
        w.writerow([ym, rows, bytes_, sha16])


def run_class(cls: str, start: str, end: str) -> None:
    if cls not in CLASSES:
        raise SystemExit(f"unknown class {cls}; choose from {list(CLASSES)}")
    source_id, prefix, _mb_hint = CLASSES[cls]
    raw_dir = SCENARIO_ROOT / "output" / "datasets" / LAYER / "raw" / cls
    raw_dir.mkdir(parents=True, exist_ok=True)

    months = list(iter_months(start, end))
    print(f"[{source_id}] {len(months)} months: {months[0]} .. {months[-1]}", flush=True)

    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) datacollect"}) as client:
        for ym in months:
            slice_key = ym
            if already_ok(LAYER, source_id, slice_key):
                print(f"  [{cls} {ym}] already ok, skip", flush=True)
                continue
            url = f"{TLC_BASE}/{prefix}_{ym}.parquet"
            dest = raw_dir / f"{prefix}_{ym}.parquet"
            t0 = time.monotonic()
            try:
                bytes_, sha16 = stream_download(client, url, dest)
                pf = pq.ParquetFile(dest)
                rows = pf.metadata.num_rows
                _append_rowcount(cls, ym, rows, bytes_, sha16)
                elapsed = time.monotonic() - t0
                record_slice(LAYER, source_id, slice_key, "ok",
                             url=url, bytes=bytes_, rows=rows, sha16=sha16,
                             elapsed_s=round(elapsed, 1))
                print(f"  [{cls} {ym}] ok rows={rows:,} bytes={bytes_/1e6:.1f}MB t={elapsed:.1f}s", flush=True)
            except Exception as exc:
                record_slice(LAYER, source_id, slice_key, "fail", url=url, error=str(exc))
                log_decision("bootstrap", source_id, "slice_skip", f"{ym}: {exc}")
                print(f"  [{cls} {ym}] FAIL {exc}", flush=True)
            time.sleep(1.5)
    log_bootstrap(source_id, "completed_run", classes=[cls], window=f"{start}..{end}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--classes", default="yellow,green,fhv,fhvhv",
                   help="comma-separated subset of yellow,green,fhv,fhvhv")
    p.add_argument("--start", default="2021-01")
    p.add_argument("--end", default="2025-12")
    args = p.parse_args(argv)
    for cls in [c.strip() for c in args.classes.split(",") if c.strip()]:
        run_class(cls, args.start, args.end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
