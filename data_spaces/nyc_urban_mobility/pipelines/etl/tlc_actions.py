from __future__ import annotations

import hashlib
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
)

LAYER = "regulation"
SOURCE_ID = "tlc_commission_actions"

URLS = [
    "https://www.nyc.gov/site/tlc/about/congestion-surcharge.page",
    "https://www.nyc.gov/site/tlc/passengers/taxi-fare.page",
    "https://www.nyc.gov/site/tlc/about/rules.page",
    "https://www.nyc.gov/site/tlc/businesses/high-volume-services.page",
    "https://www.nyc.gov/site/tlc/about/press-releases.page",
    "https://www.nyc.gov/site/tlc/about/commission-meetings.page",
    "https://congestionreliefzone.mta.info/tolling",
]


def main(argv: list[str] | None = None) -> int:
    docs_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / "tlc_actions"
    docs_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": "datacollect/nyc_urban_mobility"},
                      timeout=60, follow_redirects=True) as client:
        for url in URLS:
            slice_key = hashlib.sha1(url.encode()).hexdigest()[:12]
            if already_ok(LAYER, SOURCE_ID, slice_key):
                continue
            try:
                resp = fetch_with_retry(client, "GET", url)
                resp.raise_for_status()
                body = resp.content
                slug = url.rsplit("/", 1)[-1].replace(".page", "") or slice_key
                if not slug:
                    slug = slice_key
                dest = docs_dir / f"{slug}.html"
                dest.write_bytes(body)
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=url, bytes=len(body),
                             sha16=hashlib.sha256(body).hexdigest()[:16],
                             saved_as=str(dest.relative_to(SCENARIO_ROOT)))
                print(f"  [{SOURCE_ID}] ok {slug}.html bytes={len(body)/1e3:.1f}KB", flush=True)
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=url, error=str(exc))
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{url}: {exc}")
                print(f"  [{SOURCE_ID}] FAIL {url}: {exc}", flush=True)
    log_bootstrap(SOURCE_ID, "completed_run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
