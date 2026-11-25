from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, fetch_with_retry, record_slice, log_bootstrap, log_decision,
    sha16_file, integrity_pdf, http_client,
)

LAYER = "state_official_release"
SOURCE_ID = "nyc_comptroller_reports"
WAYBACK = "https://web.archive.org/web/2026/"

KW_RE = re.compile(
    r"(econ|newsletter|monthly|job|labor|workforce|wage|budget|fiscal|"
    r"spotlight|employ|industry|housing|tax|revenue|by-the-numbers|nyc-|"
    r"new-york|outlook|hire)",
    re.IGNORECASE,
)


def _discover_via_cdx(client) -> list[str]:
    urls = set()
    for year in range(2018, 2027):
        api = (
            f"https://web.archive.org/cdx/search/cdx?"
            f"url=comptroller.nyc.gov/wp-content/uploads/{year}"
            f"&matchType=prefix&output=json"
            f"&filter=mimetype:application/pdf"
            f"&filter=statuscode:200"
            f"&collapse=urlkey&limit=3000"
        )
        try:
            r = fetch_with_retry(client, "GET", api)
            if r.status_code != 200:
                log_decision("bootstrap", SOURCE_ID, "cdx_fail",
                             f"{year}: http_{r.status_code}")
                continue
            rows = json.loads(r.text)
            for row in rows[1:]:
                u = row[2]
                if KW_RE.search(u):
                    urls.add(u)
        except Exception as exc:
            log_decision("bootstrap", SOURCE_ID, "cdx_exc",
                         f"{year}: {exc}")
    return sorted(urls)


def bootstrap() -> dict:
    docs = doc_dir(LAYER, "nyc_comptroller")
    reports = docs / "reports"
    reports.mkdir(parents=True, exist_ok=True)

    n_ok = n_fail = 0
    with http_client() as client:
        urls = _discover_via_cdx(client)
        log_decision("bootstrap", SOURCE_ID, "discovered",
                     f"{len(urls)} candidate PDFs via Wayback CDX")

        for canonical in urls:
            slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_",
                          canonical.rsplit("/", 1)[-1])[:80]
            dest = reports / slug
            slice_key = slug
            if dest.exists() and dest.stat().st_size > 50_000:
                ok, why = integrity_pdf(dest)
                if ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 doc=True, sha=sha16_file(dest),
                                 url=canonical, bytes=dest.stat().st_size)
                    n_ok += 1
                    continue

            wayback_url = WAYBACK + canonical
            try:
                resp = fetch_with_retry(client, "GET", wayback_url)
                if resp.status_code != 200 or len(resp.content) < 50_000:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True,
                                 reason=f"http_{resp.status_code}_size_{len(resp.content)}",
                                 url=canonical)
                    n_fail += 1
                    continue
                dest.write_bytes(resp.content)
                ok, why = integrity_pdf(dest)
                if not ok:
                    dest.unlink(missing_ok=True)
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=why, url=canonical)
                    n_fail += 1
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             doc=True, sha=sha16_file(dest),
                             url=canonical, bytes=dest.stat().st_size,
                             wayback_url=wayback_url)
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=str(exc), url=canonical)
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok",
                  discovered=len(urls), docs_ok=n_ok, docs_fail=n_fail)
    return {"kind": "module",
            "discovered": len(urls), "docs_ok": n_ok, "docs_fail": n_fail}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
