from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, stream_to_file, record_slice, log_bootstrap, log_decision,
    already_ok, sha16_file, integrity_pdf, http_client, fetch_with_retry,
)

LAYER = "regional_survey"
SOURCE_ID = "beige_book_ny_district"

RELEASE_DATES = [
    "20180117", "20180307", "20180418", "20180530", "20180711",
    "20180829", "20181024", "20181205",
    "20190116", "20190306", "20190417", "20190529", "20190717",
    "20190904", "20191016", "20191127",
    "20200115", "20200304", "20200415", "20200527", "20200715",
    "20200902", "20201021", "20201202",
    "20210113", "20210303", "20210414", "20210602", "20210714",
    "20210908", "20211020", "20211201",
    "20220112", "20220302", "20220420", "20220601", "20220713",
    "20220907", "20221019", "20221130",
    "20230118", "20230308", "20230419", "20230531", "20230712",
    "20230906", "20231018", "20231129",
    "20240117", "20240306", "20240417", "20240529", "20240717",
    "20240904", "20241023", "20241204",
    "20250115", "20250305", "20250416", "20250604", "20250716",
    "20250903", "20251015", "20251203",
    "20260114", "20260304", "20260415",
]


def bootstrap() -> dict:
    out = doc_dir(LAYER, "beige_book")
    out.mkdir(parents=True, exist_ok=True)
    n_ok = n_fail = 0
    with http_client() as client:
        for date_str in RELEASE_DATES:
            slice_key = date_str
            if already_ok(LAYER, SOURCE_ID, slice_key, doc=True):
                n_ok += 1
                continue
            url = f"https://www.federalreserve.gov/monetarypolicy/files/BeigeBook_{date_str}.pdf"
            dest = out / f"BeigeBook_{date_str}.pdf"
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200 or len(resp.content) < 100_000:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=f"http_{resp.status_code}",
                                 url=url)
                    n_fail += 1
                    continue
                dest.write_bytes(resp.content)
                ok, why = integrity_pdf(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=why, url=url)
                    n_fail += 1
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             doc=True, sha=sha16_file(dest), url=url,
                             bytes=dest.stat().st_size,
                             release_date=f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}")
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=str(exc), url=url)
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{date_str}: {exc}")
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok",
                  docs_ok=n_ok, docs_fail=n_fail,
                  expected=len(RELEASE_DATES))
    return {"kind": "module", "docs_ok": n_ok,
            "docs_fail": n_fail, "expected": len(RELEASE_DATES)}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
