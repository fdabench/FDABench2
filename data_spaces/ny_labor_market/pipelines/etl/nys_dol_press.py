from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_dir, fetch_with_retry, record_slice, log_bootstrap, log_decision,
    already_ok, sha16_file, integrity_html, integrity_pdf, http_client,
)

LAYER = "state_official_release"
SOURCE_ID = "nys_dol_press_releases"
BASE = "https://dol.ny.gov"

INDEX_PAGES = [f"{BASE}/press"] + [f"{BASE}/press?page={i}" for i in range(1, 60)]

LABOR_KW = re.compile(
    r"(unemployment|employment|labor|jobs|payroll|wage|hire)",
    re.IGNORECASE,
)


def bootstrap() -> dict:
    docs = doc_dir(LAYER, "nys_dol")
    releases_dir = docs / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    indexes_dir = docs / "indexes"
    indexes_dir.mkdir(parents=True, exist_ok=True)

    found_links: dict[str, str] = {}
    n_idx_ok = 0

    with http_client() as client:
        for page_idx, url in enumerate(INDEX_PAGES):
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200:
                    if page_idx > 1:
                        break
                    log_decision("bootstrap", SOURCE_ID, "index_fail",
                                 f"{url}: http_{resp.status_code}")
                    continue
                idx_path = indexes_dir / f"page_{page_idx:03d}.html"
                idx_path.write_bytes(resp.content)
                ok, _ = integrity_html(idx_path, min_visible_bytes=2000)
                if ok:
                    n_idx_ok += 1
                page_text = resp.text
                new_count = 0
                for m in re.finditer(
                        r'<a\s+[^>]*href="(/news/[^"]+)"[^>]*>([^<]{5,200})</a>',
                        page_text):
                    slug, title = m.group(1), m.group(2).strip()
                    if not LABOR_KW.search(title):
                        continue
                    full_url = urljoin(BASE, slug)
                    if full_url not in found_links:
                        found_links[full_url] = title
                        new_count += 1
                if page_idx >= 2 and new_count == 0:
                    break
            except Exception as exc:
                log_decision("bootstrap", SOURCE_ID, "index_exc",
                             f"{url}: {exc}")
                if page_idx > 1:
                    break

        n_html_ok = n_pdf_ok = n_fail = 0
        for url, title in sorted(found_links.items()):
            slug = url.rsplit("/", 1)[-1]
            slice_key = slug
            if already_ok(LAYER, SOURCE_ID, slice_key, doc=True):
                n_html_ok += 1
                continue
            dest = releases_dir / f"{slug}.html"
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200 or len(resp.content) < 4000:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True,
                                 reason=f"http_{resp.status_code}",
                                 url=url)
                    n_fail += 1
                    continue
                dest.write_bytes(resp.content)
                ok, why = integrity_html(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 doc=True, reason=why, url=url)
                    n_fail += 1
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             doc=True, sha=sha16_file(dest), url=url,
                             title=title[:120],
                             bytes=dest.stat().st_size)
                n_html_ok += 1
                pdf_links = re.findall(
                    r'href="([^"]+\.pdf)"', resp.text)
                for plink in pdf_links:
                    plink = urljoin(BASE, plink)
                    if "dol.ny.gov" not in plink and "ny.gov" not in plink:
                        continue
                    pslug = re.sub(r"[^a-zA-Z0-9_.-]+", "_",
                                    plink.rsplit("/", 1)[-1])[:80]
                    pdest = releases_dir / "pdfs" / f"{slug}__{pslug}"
                    pdest.parent.mkdir(parents=True, exist_ok=True)
                    if pdest.exists() and pdest.stat().st_size > 10_000:
                        continue
                    try:
                        pr = fetch_with_retry(client, "GET", plink)
                        if pr.status_code != 200 or len(pr.content) < 10_000:
                            continue
                        pdest.write_bytes(pr.content)
                        ok, why = integrity_pdf(pdest)
                        if not ok:
                            pdest.unlink(missing_ok=True)
                            continue
                        record_slice(LAYER, SOURCE_ID,
                                     f"{slug}:pdf:{pslug}", "ok",
                                     doc=True, sha=sha16_file(pdest),
                                     url=plink,
                                     bytes=pdest.stat().st_size)
                        n_pdf_ok += 1
                    except Exception:
                        pass
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             doc=True, reason=str(exc), url=url)
                n_fail += 1

    log_bootstrap(SOURCE_ID, "ok",
                  index_pages_ok=n_idx_ok,
                  releases_html_ok=n_html_ok,
                  releases_pdfs_ok=n_pdf_ok,
                  failed=n_fail,
                  total_discovered=len(found_links))
    return {"kind": "module",
            "index_pages_ok": n_idx_ok,
            "releases_html_ok": n_html_ok,
            "pdfs_ok": n_pdf_ok,
            "discovered": len(found_links)}


run_sync = bootstrap


if __name__ == "__main__":
    print(bootstrap())
