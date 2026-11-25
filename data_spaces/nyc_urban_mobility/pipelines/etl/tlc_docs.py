from __future__ import annotations

import sys
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    log_bootstrap,
    log_decision,
    record_slice,
    stream_download,
)

LAYER = "regulation"
SOURCE_ID = "tlc_trip_records_docs"

PDF_URLS = [
    "https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf",
    "https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_green.pdf",
    "https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_fhv.pdf",
    "https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_hvfhs.pdf",
    "https://www.nyc.gov/assets/tlc/downloads/pdf/trip_record_user_guide.pdf",
]


def main(argv: list[str] | None = None) -> int:
    docs_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / "tlc_data_dictionaries"
    docs_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"},
                      timeout=120, follow_redirects=True) as client:
        for url in PDF_URLS:
            slice_key = Path(url).name
            if already_ok(LAYER, SOURCE_ID, slice_key):
                continue
            dest = docs_dir / slice_key
            try:
                bytes_, sha16 = stream_download(client, url, dest)
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=url, bytes=bytes_, sha16=sha16)
                print(f"  [{SOURCE_ID}] ok {slice_key} bytes={bytes_/1e3:.1f}KB", flush=True)
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=url, error=str(exc))
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{slice_key}: {exc}")
                print(f"  [{SOURCE_ID}] FAIL {slice_key}: {exc}", flush=True)
    log_bootstrap(SOURCE_ID, "completed_run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
