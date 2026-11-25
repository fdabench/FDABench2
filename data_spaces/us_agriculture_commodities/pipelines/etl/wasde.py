from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, tables_dir, doc_raw_dir, fetch_with_retry, record_slice,
    log_decision, log_bootstrap, already_ok, sha16_file, stream_to_file,
    integrity_check_pdf,
)

LAYER = "outlook"
SOURCE_ID = "wasde_monthly"
INDEX_BASE = "https://usda.library.cornell.edu/concern/publications/3t945q76s"
HOST = "https://usda.library.cornell.edu"

MMYY_PAT = re.compile(r'/sites/default/release-files/(\d+)/wasde(\d{4})\.(pdf|xls|xlsx)')


def find_releases(client: httpx.Client) -> list[tuple[str, str, str, str]]:
    all_releases: dict[str, tuple[str, str, str]] = {}
    for page in range(1, 8):
        url = f"{INDEX_BASE}?page={page}"
        try:
            resp = fetch_with_retry(client, "GET", url)
            html = resp.text
        except Exception as exc:
            log_decision("bootstrap", SOURCE_ID, "index_fail", f"page {page}: {exc}")
            continue
        found_any = False
        for m in MMYY_PAT.finditer(html):
            rel_id, mmyy, ext = m.group(1), m.group(2), m.group(3)
            href = m.group(0)
            full = HOST + href
            key = f"{mmyy}-{ext}"
            if key not in all_releases:
                all_releases[key] = (rel_id, mmyy, ext)
                all_releases[key] = (rel_id, mmyy, ext, full)
                found_any = True
        if not found_any and page > 1:
            break
    out = []
    for key, val in all_releases.items():
        if len(val) == 4:
            out.append((val[0], val[1], val[2], val[3]))
    return out


def in_window(mmyy: str, start: str = "0122", end: str = "0426") -> bool:
    def to_int(s: str) -> int:
        m, y = int(s[:2]), int(s[2:])
        return (2000 + y) * 12 + m
    return to_int(start) <= to_int(mmyy) <= to_int(end)


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        releases = find_releases(client)
        print(f"  found {len(releases)} release files in index")
        for rel_id, mmyy, ext, url in sorted(releases, key=lambda r: r[1]):
            if not in_window(mmyy):
                continue
            slice_key = f"{mmyy}.{ext}"
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {slice_key}: cached"); continue
            try:
                if ext == "pdf":
                    dest = doc_raw_dir(LAYER, SOURCE_ID) / f"wasde{mmyy}.pdf"
                else:
                    dest = raw_dir(LAYER, SOURCE_ID) / f"wasde{mmyy}.{ext}"
                stream_to_file(client, url, dest)
                if ext == "pdf":
                    ok, reason = integrity_check_pdf(dest)
                    if not ok:
                        record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                     url=url, error=reason)
                        log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                                     f"{slice_key}: {reason}")
                        continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=url, bytes=dest.stat().st_size,
                             sha16=sha16_file(dest), release_id=rel_id)
                completed.append(slice_key)
                print(f"  {slice_key}: OK")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=url, error=str(exc)[:300])
                log_decision("bootstrap", SOURCE_ID, "slice_skip",
                             f"{slice_key}: {exc}")
                print(f"  {slice_key}: FAIL {exc}")

    xls_dir = raw_dir(LAYER, SOURCE_ID)
    inv = []
    for p in sorted(xls_dir.glob("wasde*.xls*")):
        inv.append({
            "filename": p.name,
            "mmyy": p.stem.replace("wasde", ""),
            "bytes": p.stat().st_size,
            "sha16": sha16_file(p),
        })
    if inv:
        out_dir = tables_dir(LAYER, SOURCE_ID) / "inventory"
        out_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(inv).to_csv(out_dir / "wasde_releases.csv", index=False)

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail",
                  releases_done=len(completed))


if __name__ == "__main__":
    main()
