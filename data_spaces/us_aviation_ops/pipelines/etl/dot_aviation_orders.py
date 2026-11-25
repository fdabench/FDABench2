from __future__ import annotations

import sys

import httpx

from . import _collect as C
from . import _doc_capture as D

LAYER = "enforcement"
SOURCE_ID = "dot_aviation_orders"
DETAIL_RE = r"\.pdf$"
CONTENT_KEYWORDS_RE = r"(order|consent|enforcement|penalty|notice|sanction|complaint|tarmac|disability|complianc)"
YEARS = [2023, 2024, 2025]
MAX_DOCS_PER_YEAR = 40


def main() -> dict | None:
    ok = 0
    fail = 0
    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for year in YEARS:
            slice_key = str(year)
            if C.already_ok(LAYER, SOURCE_ID, slice_key):
                ok += 1
                continue
            try:
                summary = D.capture_year(
                    client=client,
                    layer=LAYER,
                    source_id=SOURCE_ID,
                    url_prefix=f"transportation.gov/sites/dot.gov/files/{year}-",
                    year=year,
                    detail_path_re=DETAIL_RE,
                    max_docs=MAX_DOCS_PER_YEAR,
                    content_year_re=CONTENT_KEYWORDS_RE,
                    cdx_year_window=(year, year + 1),
                    file_ext=".pdf",
                    mimetype="application/pdf",
                )
            except Exception as exc:
                C.record_slice(LAYER, SOURCE_ID, slice_key, "fail", error=str(exc))
                C.log_decision("bootstrap", SOURCE_ID, "slice_skip", f"{year}: {exc}")
                fail += 1
                continue
            status = "ok" if summary["fetched_ok"] > 0 else "fail"
            C.record_slice(LAYER, SOURCE_ID, slice_key, status, year=year, **summary)
            if status == "ok":
                ok += 1
            else:
                fail += 1

    summary = {"kind": SOURCE_ID, "ok": ok, "fail": fail}
    C.log_bootstrap(SOURCE_ID, "done", **summary)
    if ok > 0:
        C.set_last_extracted(SOURCE_ID)
    return summary


if __name__ == "__main__":
    print(main())
