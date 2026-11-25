from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, fetch_with_retry, record_slice, log_bootstrap, log_decision,
    sha16_file, integrity_pdf, integrity_html, http_client,
)

LAYER = "state_official_release"
SOURCE_ID = "nys_comptroller_reports"

WAYBACK = "https://web.archive.org/web/2026/"

INDEX_PAGES = [
    f"{WAYBACK}https://www.osc.ny.gov/reports",
    f"{WAYBACK}https://www.osc.ny.gov/reports/economy",
    f"{WAYBACK}https://www.osc.ny.gov/reports/economic-reports",
    f"{WAYBACK}https://www.osc.ny.gov/reports/osdc/new-york-city",
    f"{WAYBACK}https://www.osc.ny.gov/reports/osdc",
    f"{WAYBACK}https://www.osc.ny.gov/files/reports/",
]


def _strip_wayback(url: str) -> str:
    m = re.match(r"https://web\.archive\.org/web/\d+(?:[a-z_]+)?/(.+)$", url)
    if m:
        return m.group(1)
    return url


def bootstrap() -> dict:
    docs = doc_dir(LAYER, "nys_comptroller")
    indexes = docs / "indexes"
    reports = docs / "reports"
    indexes.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)

    found = set()
    n_idx = 0
    with http_client() as client:
        for url in INDEX_PAGES:
            slug = re.sub(r"[^a-z0-9]+", "_",
                          url.split("osc.ny.gov/")[-1].lower())[:80] or "root"
            dest = indexes / f"{slug}.html"
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200:
                    log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                                 f"{url}: http_{resp.status_code}")
                    continue
                dest.write_bytes(resp.content)
                ok, _ = integrity_html(dest, min_visible_bytes=2000)
                if ok:
                    n_idx += 1
                for m in re.finditer(
                        rb'href=["\'](/web/\d+/https?://[^"\']*\.pdf)["\']',
                        resp.content):
                    link = m.group(1).decode("utf-8", errors="ignore")
                    full = "https://web.archive.org" + link
                    if "osc.ny.gov" in full:
                        found.add(full)
                for m in re.finditer(
                        rb'href=["\'](https?://[^"\']*osc\.ny\.gov[^"\']*\.pdf)["\']',
                        resp.content):
                    link = m.group(1).decode("utf-8", errors="ignore")
                    found.add(WAYBACK + link)
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "fetch_fail",
                             f"{url}: {exc}")

        n_ok = n_fail = 0
        for link in sorted(found):
            canonical = _strip_wayback(link)
            slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_",
                          canonical.rsplit("/", 1)[-1])[:80]
            dest = reports / slug
            slice_key = slug
            if dest.exists() and dest.stat().st_size > 50_000:
                ok, why = integrity_pdf(dest)
                if ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 doc=True, sha=sha16_file(dest),
                                 url=canonical, bytes=dest.stat().st_size,
                                 wayback_url=link)
                    n_ok += 1
                    continue
            try:
                resp = fetch_with_retry(client, "GET", link)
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
                             wayback_url=link)
                n_ok += 1
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=str(exc), url=canonical)
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok",
                  index_pages=n_idx, docs_ok=n_ok, docs_fail=n_fail,
                  found_links=len(found))
    return {"kind": "module", "index_pages": n_idx,
            "docs_ok": n_ok, "docs_fail": n_fail,
            "found_links": len(found)}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
