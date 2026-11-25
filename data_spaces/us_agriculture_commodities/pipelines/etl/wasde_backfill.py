from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    raw_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, integrity_check_pdf,
)

LAYER = "outlook"
SOURCE_ID = "wasde_monthly"

CDX_API = "https://web.archive.org/cdx/search/cdx"
WB_RAW = "https://web.archive.org/web/{ts}id_/{url}"

TARGETS: list[tuple[int, int]] = []
for year in (2022, 2023, 2024, 2025):
    for month in range(1, 13):
        if year == 2025 and month > 10:
            break
        TARGETS.append((year, month))


def _ym_offset(year: int, month: int, delta_months: int) -> tuple[int, int]:
    m = month + delta_months
    y = year + (m - 1) // 12
    m = ((m - 1) % 12) + 1
    return y, m


def cdx_lookup(client: httpx.Client, year: int, month: int) -> tuple[str, str] | None:
    fname = f"wasde{month:02d}{year % 100:02d}.pdf"
    for delta_low, delta_high in [(0, 0), (-1, 1), (-2, 2)]:
        y_lo, m_lo = _ym_offset(year, month, delta_low)
        y_hi, m_hi = _ym_offset(year, month, delta_high)
        params = {
            "url": f"www.usda.gov/oce/commodity/wasde/{fname}",
            "output": "json",
            "filter": ["statuscode:200", "mimetype:application/pdf"],
            "from": f"{y_lo}{m_lo:02d}01",
            "to": f"{y_hi}{m_hi:02d}28",
            "limit": "1",
        }
        try:
            resp = fetch_with_retry(client, "GET", CDX_API, params=params)
        except Exception:
            continue
        if resp.status_code != 200 or not resp.content:
            continue
        rows = resp.json()
        if len(rows) >= 2:
            _urlkey, ts, original, *_ = rows[1]
            return ts, original
    return None


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    failures: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        for year, month in TARGETS:
            slice_key = f"wayback-{year}-{month:02d}"
            if already_ok(LAYER, SOURCE_ID, slice_key):
                continue
            try:
                hit = cdx_lookup(client, year, month)
                if not hit:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 error="no_wayback_snapshot_in_month")
                    failures.append(slice_key)
                    continue
                ts, original = hit
                wb_url = WB_RAW.format(ts=ts, url=original)
                resp = fetch_with_retry(client, "GET", wb_url)
                if resp.status_code != 200 or not resp.content:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=wb_url, error=f"HTTP {resp.status_code}")
                    failures.append(slice_key)
                    continue
                fname = f"wasde{month:02d}{year % 100:02d}.pdf"
                dest = raw_dir(LAYER, SOURCE_ID) / fname
                dest.write_bytes(resp.content)
                doc_dest = (dest.parents[3] / "documents" / LAYER /
                            SOURCE_ID / "raw" / fname)
                doc_dest.parent.mkdir(parents=True, exist_ok=True)
                doc_dest.write_bytes(resp.content)
                ok, why = integrity_check_pdf(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=wb_url, bytes=dest.stat().st_size, error=why)
                    failures.append(slice_key)
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=wb_url, original_url=original,
                             wayback_timestamp=ts,
                             bytes=dest.stat().st_size,
                             sha16=sha16_file(dest),
                             path=str(dest))
                completed.append(slice_key)
                print(f"  {slice_key}: OK ({dest.stat().st_size:,} B)")
                time.sleep(0.5)
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             error=str(exc)[:200])
                failures.append(slice_key)
                print(f"  {slice_key}: FAIL {exc}")

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail",
                  backfill_done=len(completed),
                  backfill_failed=len(failures),
                  source="wayback_machine")
    print(f"\nwasde_backfill: {len(completed)} OK / {len(failures)} FAIL of {len(TARGETS)}")


if __name__ == "__main__":
    main()
