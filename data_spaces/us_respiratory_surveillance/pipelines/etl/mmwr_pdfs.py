from __future__ import annotations

import re
import time
from typing import Any

import httpx

from ._collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    integrity_html,
    integrity_pdf,
    log_decision,
    record_doc_slice,
    sha16,
    iter_mmwr_weeks,
    WINDOW_END,
    WINDOW_START,
    write_last_extracted,
    doc_manifest_path,
    already_ok,
)

LAYER = "public_health_communication"
SOURCE = "cdc_mmwr_pdfs"


def _vol(year: int) -> int:
    return year - 1951


def _candidate_pdf_urls(year: int, week: int) -> list[str]:
    v = _vol(year)
    base = f"https://www.cdc.gov/mmwr/volumes/{v}/wr/pdfs"
    return [
        f"{base}/mm{v}{week:02d}-H.pdf",
        f"{base}/mm{v}{week:02d}.pdf",
        f"{base}/mm{v}{week:02d}a1-H.pdf",
    ]


def run() -> None:
    docs_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / SOURCE
    raw_dir = docs_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}

    manifest = doc_manifest_path(LAYER, SOURCE)
    with httpx.Client(headers=headers, timeout=60, follow_redirects=True) as client:
        for year, week in iter_mmwr_weeks(WINDOW_START, WINDOW_END):
            slice_key = f"mm{_vol(year)}{week:02d}"
            if already_ok(manifest, SOURCE, slice_key):
                continue
            tried: list[tuple[str, int]] = []
            saved = False
            try:
                for pdf_url in _candidate_pdf_urls(year, week):
                    pdf_resp = fetch_with_retry(client, "GET", pdf_url)
                    tried.append((pdf_url, pdf_resp.status_code))
                    if pdf_resp.status_code != 200:
                        continue
                    ok, reason = integrity_pdf(pdf_resp.content)
                    if not ok:
                        log_decision("bootstrap", SOURCE, "integrity_fail",
                                     f"{slice_key} {pdf_url}: {reason}")
                        continue
                    (raw_dir / f"{slice_key}.pdf").write_bytes(pdf_resp.content)
                    record_doc_slice(LAYER, SOURCE, slice_key, "ok",
                                     url=pdf_url, mmwr_year=year, mmwr_week=week,
                                     bytes=len(pdf_resp.content),
                                     sha16=sha16(pdf_resp.content))
                    saved = True
                    time.sleep(0.6)
                    break
                if not saved:
                    record_doc_slice(LAYER, SOURCE, slice_key, "fail",
                                     reason="all_candidates_failed", tried=tried,
                                     mmwr_year=year, mmwr_week=week)
                    log_decision("bootstrap", SOURCE, "slice_skip",
                                 f"{slice_key}: tried {tried}")
            except Exception as exc:
                record_doc_slice(LAYER, SOURCE, slice_key, "fail",
                                 error=str(exc), mmwr_year=year, mmwr_week=week)
                log_decision("bootstrap", SOURCE, "slice_skip", f"{slice_key}: {exc}")

    write_last_extracted(SOURCE)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
