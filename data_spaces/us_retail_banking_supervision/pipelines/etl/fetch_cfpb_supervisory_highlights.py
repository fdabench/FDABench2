from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, already_done, write_decision,
)

SOURCE_ID = "cfpb_supervisory_highlights"
LAYER = "supervisory_doc"
INDEX_URL = "https://www.consumerfinance.gov/data-research/research-reports/?topics=supervision"

WINDOW_START = date(2018, 1, 1)
WINDOW_END = date(2026, 4, 30)

RESEARCH_APIS = [
    (
        "https://www.consumerfinance.gov/api/external/wagtail/v2/pages/"
        "?type=research.ResearchReportPage&fields=*&limit=100&order=-date_published&search=supervisory%20highlights"
    ),
    (
        "https://www.consumerfinance.gov/api/external/wagtail/v2/pages/"
        "?type=research.ResearchReport&fields=*&limit=100&order=-date_published&search=supervisory%20highlights"
    ),
]
PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
REPORT_HREF_RE = re.compile(r'href=["\'](/data-research/research-reports/[^"\']+/)["\']', re.IGNORECASE)
TITLE_RE = re.compile(r"supervisory.{0,5}highlights?", re.IGNORECASE)


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _extract_pdf_urls(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in PDF_HREF_RE.findall(html):
        url = _normalize_url(href, base_url)
        host = urllib.parse.urlparse(url).netloc.lower()
        if host.endswith("consumerfinance.gov") or host == "files.consumerfinance.gov":
            urls.add(url)
    return urls


def _extract_report_paths(html: str) -> set[str]:
    paths: set[str] = set()
    for match in REPORT_HREF_RE.finditer(html):
        path = match.group(1)
        start = max(0, match.start() - 500)
        end = min(len(html), match.end() + 500)
        context = html[start:end]
        if "supervisory-highlights" in path.lower() or TITLE_RE.search(context):
            paths.add(path)
    return paths


def _walk_html_listing() -> set[str]:
    report_urls: set[str] = set()
    seen_pages: set[str] = set()
    for page in range(1, 10):
        url = f"{INDEX_URL}&page={page}" if page > 1 else INDEX_URL
        if url in seen_pages:
            break
        seen_pages.add(url)
        r = http_get(url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            break
        html = r.content.decode("utf-8", errors="replace")
        paths = _extract_report_paths(html)
        for path in paths:
            report_urls.add(_normalize_url(path, url))
        if page > 1 and not paths:
            break
        if "Next" not in html and "rel=\"next\"" not in html and "rel='next'" not in html:
            break
    return report_urls


def _walk_wagtail_reports() -> set[str]:
    report_urls: set[str] = set()
    for api in RESEARCH_APIS:
        offset = 0
        while True:
            sep = "&" if "?" in api else "?"
            url = f"{api}{sep}offset={offset}"
            r = http_get(url, timeout=60.0, max_retries=1)
            if r.error or r.status != 200:
                break
            try:
                data = json.loads(r.content)
            except Exception:
                break
            items = data.get("items", [])
            if not items:
                break
            for item in items:
                title = item.get("title", "")
                if not TITLE_RE.search(title):
                    continue
                meta = item.get("meta") or {}
                html_url = meta.get("html_url")
                slug = meta.get("slug")
                if html_url:
                    report_urls.add(html_url)
                elif slug:
                    report_urls.add(f"https://www.consumerfinance.gov/data-research/research-reports/{slug}/")
            total = (data.get("meta") or {}).get("total_count", 0)
            offset += len(items)
            if offset >= total or offset >= 500:
                break
    return report_urls


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "cfpb_supervisory_highlights"
    ds_dir = DATASETS_ROOT / LAYER / "cfpb_supervisory_highlights"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    report_urls = _walk_wagtail_reports() | _walk_html_listing()
    sh_urls: set[str] = set()
    for page_url in sorted(report_urls):
        page_r = http_get(page_url, timeout=60.0, max_retries=1)
        if page_r.error or page_r.status != 200:
            continue
        page_html = page_r.content.decode("utf-8", errors="replace")
        if not TITLE_RE.search(page_html):
            continue
        sh_urls.update(_extract_pdf_urls(page_html, page_url))

    sh_urls = sorted(sh_urls)
    logger.info("[%s] %d candidate PDFs", SOURCE_ID, len(sh_urls))

    n_ok = 0
    n_fail = 0
    for pdf_url in sh_urls:
        fname = pdf_url.rsplit("/", 1)[-1]
        slice_key = f"pdf={fname}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        pr = http_get(pdf_url, timeout=180.0)
        if pr.error or pr.status != 200:
            append_manifest(
                ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                              retrieved_at=now_iso(), url=pdf_url,
                              integrity_reason=pr.error or f"http_{pr.status}"), LAYER)
            n_fail += 1
            continue
        ok, reason = pdf_integrity_ok(pr.content)
        if not ok:
            append_manifest(
                ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                              retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                              integrity_reason=reason), LAYER)
            n_fail += 1
            continue
        out = doc_dir / fname
        write_bytes(out, pr.content)
        append_manifest(
            ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                          retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                          sha16=sha16(pr.content), md5=md5(pr.content)), LAYER)
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok", pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_pdf_links",
            skip_reason_detail="CFPB Wagtail report API variants and paginated reports HTML produced no Supervisory Highlights PDFs in this run.",
            date=now_iso()[:10],
        )
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
