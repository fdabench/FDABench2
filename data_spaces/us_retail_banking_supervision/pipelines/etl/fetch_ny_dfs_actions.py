from __future__ import annotations

import re
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done,
)

SOURCE_ID = "ny_dfs_actions"
LAYER = "enforcement_action"

INDEX_YEARS = list(range(2018, 2027))
INDEX_URLS = [
    f"https://www.dfs.ny.gov/reports_and_publications/press_releases/{y}"
    for y in INDEX_YEARS
] + ["https://www.dfs.ny.gov/reports_and_publications/press_releases"]

PRESS_PAGE_RE = re.compile(
    r'href="(/reports_and_publications/press_releases/pr[\d_]+)"', re.IGNORECASE,
)
PDF_HREF_RE = re.compile(r'href="([^\"]+\.pdf)"', re.IGNORECASE)
BANKING_KEYWORDS = re.compile(
    r"\b(bank|deposit|collection|credit|zelle|overdraft|fraud|bsa|aml|"
    r"part\s*500|cybersec|debt|fintech|servicer|servicing|lender|mortgage|"
    r"check|fee|nsf)\b",
    re.IGNORECASE,
)


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "ny_dfs_actions"
    ds_dir = DATASETS_ROOT / LAYER / "ny_dfs_actions"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    page_paths: set[str] = set()
    for ix in INDEX_URLS:
        r = http_get(ix, timeout=60.0)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        for p in PRESS_PAGE_RE.findall(html):
            page_paths.add(p)

    logger.info("[%s] %d press-release pages", SOURCE_ID, len(page_paths))

    n_ok = 0
    n_fail = 0
    for path in sorted(page_paths):
        page_url = f"https://www.dfs.ny.gov{path}"
        slug = path.rstrip("/").rsplit("/", 1)[-1]
        slice_key = f"slug={slug}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        r = http_get(page_url, timeout=60.0)
        if r.error or r.status != 200:
            n_fail += 1
            continue
        html = r.content.decode("utf-8", errors="replace")
        if not BANKING_KEYWORDS.search(html):
            continue
        out_html = doc_dir / f"{slug}.html"
        write_text(out_html, html)
        pdf_urls = sorted(set(PDF_HREF_RE.findall(html)))
        pdf_urls = [u if u.startswith("http") else f"https://www.dfs.ny.gov{u}" for u in pdf_urls]
        pdf_ok_count = 0
        for pdf_url in pdf_urls:
            fname = pdf_url.rsplit("/", 1)[-1]
            pr = http_get(pdf_url, timeout=120.0)
            if pr.error or pr.status != 200:
                continue
            ok, reason = pdf_integrity_ok(pr.content)
            if not ok:
                continue
            out = doc_dir / slug / fname
            write_bytes(out, pr.content)
            pdf_ok_count += 1
        append_manifest(
            ManifestEntry(
                source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                retrieved_at=now_iso(), url=page_url,
                bytes=len(html.encode("utf-8")),
                sha16=sha16(html.encode("utf-8")),
                extra={"pdfs_attached": pdf_ok_count},
            ), LAYER,
        )
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        pages_ok=n_ok, pages_fail=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
