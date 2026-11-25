from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, stream_to_file,
)

LAYER = "farm_income"
SOURCE_ID = "ers_farm_income_annual"

DATA_PAGE = "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/data-files-us-and-state-level-farm-income-and-wealth-statistics"
CANDIDATE_URLS = [
    "https://www.ers.usda.gov/media/4867/ers-farm-income-and-wealth-statistics-data-archive.zip",
    "https://www.ers.usda.gov/media/7007/february-5-2026-release.zip",
    "https://www.ers.usda.gov/media/4866/september-3-2025-release.zip",
    "https://www.ers.usda.gov/media/4532/farmincomewealthstatisticsdata2025-02.zip",
    "https://www.ers.usda.gov/media/4865/us-farm-sector-financial-indicators-2019-26f.xlsx",
]

URL_PAT = re.compile(r'href="(https?://[^"]*\.(?:xlsx?|csv))"', re.IGNORECASE)
RELPAT = re.compile(r'href="(/[^"]*\.(?:xlsx?|csv))"', re.IGNORECASE)


def discover_urls(client: httpx.Client) -> list[str]:
    try:
        resp = fetch_with_retry(client, "GET", DATA_PAGE)
        html = resp.text
    except Exception:
        return []
    found = set()
    for m in URL_PAT.finditer(html):
        found.add(m.group(1))
    for m in RELPAT.finditer(html):
        found.add("https://www.ers.usda.gov" + m.group(1))
    return [u for u in found if "48144" in u or "farmincome" in u.lower() or "stateincome" in u.lower()]


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        urls = discover_urls(client)
        for u in CANDIDATE_URLS:
            if u not in urls:
                urls.append(u)
        print(f"  trying {len(urls)} candidate URLs")
        for url in urls:
            fname = url.rsplit("/", 1)[-1]
            slice_key = fname
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {slice_key}: cached"); continue
            try:
                dest = raw_dir(LAYER, SOURCE_ID) / fname
                stream_to_file(client, url, dest)
                if dest.stat().st_size < 1024:
                    raise RuntimeError(f"too_small_{dest.stat().st_size}")
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=url, bytes=dest.stat().st_size, sha16=sha16_file(dest))
                completed.append(slice_key)
                print(f"  {slice_key}: OK ({dest.stat().st_size:,} bytes)")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=url, error=str(exc)[:300])

        inv = []
        for p in raw_dir(LAYER, SOURCE_ID).glob("*"):
            if p.is_file():
                inv.append({"filename": p.name, "bytes": p.stat().st_size, "sha16": sha16_file(p)})
        if inv:
            out = tables_dir(LAYER, SOURCE_ID) / "inventory"
            out.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(inv).to_csv(out / "ers_farm_income_files.csv", index=False)

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail",
                  files_done=len(completed))


if __name__ == "__main__":
    main()
