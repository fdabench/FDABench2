from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date

import httpx

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done, write_decision, USER_AGENT,
)

SOURCE_ID = "fdic_enforcement"
LAYER = "enforcement_action"

WINDOW_START = date(2018, 1, 1)
WINDOW_END = date(2026, 4, 30)

SALESFORCE_APEX = "https://orders.fdic.gov/services/apexrest/FDICOrderSearch"
SALESFORCE_SOQL = (
    "https://orders.fdic.gov/services/data/v50.0/query?"
    "q=SELECT+Id,Name,Order_Date__c,Docket_Number__c+FROM+Order__c+"
    "WHERE+Order_Date__c+>=2018-01-01+AND+Order_Date__c+<=2026-04-30"
)
LEGACY_DATASET = "https://orders.fdic.gov/s/api/dataset/orders"
OFFICIAL_ARCHIVE_URLS = [
    "https://archive.fdic.gov/enforcement/",
    "https://www.fdic.gov/bank/individual/enforcement/",
    "https://www.fdic.gov/news/press-releases/",
]
BANKFIND_ENDPOINTS = [
    "https://banks.data.fdic.gov/api/enforcement?limit=100&offset=0&format=json",
    "https://banks.data.fdic.gov/api/orders?limit=100&offset=0&format=json",
    "https://banks.data.fdic.gov/api/enforcement-actions?limit=100&offset=0&format=json",
]
WAYBACK_CDX = (
    "https://web.archive.org/cdx/search/cdx?"
    "url=orders.fdic.gov/*"
    "&output=json&filter=statuscode:200&collapse=urlkey&limit=5000"
    "&from=20180101&to=20260430"
)
GITHUB_SEARCH = (
    "https://api.github.com/search/code?"
    "q=%22orders.fdic.gov/sfc/servlet.shepherd/document/download%22+org:FDICgov&per_page=50"
)
SEED_DOWNLOAD_URLS = [
    "https://orders.fdic.gov/sfc/servlet.shepherd/document/download/069SJ000016cwDXYAY?operationContext=S1",
    "https://orders.fdic.gov/sfc/servlet.shepherd/document/download/0693d00000BrElHAAV?operationContext=S1",
    "https://orders.fdic.gov/sfc/servlet.shepherd/document/download/0693d00000CMxbNAAT?operationContext=S1",
    "https://orders.fdic.gov/sfc/servlet.shepherd/document/download/0693d00000CTBl4AAH?operationContext=S1",
    "https://orders.fdic.gov/sfc/servlet.shepherd/document/download/0693d00000Dl5geAAB?operationContext=S1",
]
PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
SHEPHERD_RE = re.compile(
    r'https?://orders\.fdic\.gov/sfc/servlet\.shepherd/document/download/[A-Za-z0-9]+(?:\?operationContext=S1)?',
    re.IGNORECASE,
)
PRESS_RELEASE_ORDER_RE = re.compile(r'href=["\']([^"\']*press-release-orders[^"\']*)["\']', re.IGNORECASE)
FDIC_RELEASE_RE = re.compile(r'href=["\']([^"\']+/news/press-releases/[^"\']+)["\']', re.IGNORECASE)


def _log_rung(n: int, reason: str, outcome: str, **extra: object) -> None:
    write_decision(
        decision=f"fallback_rung_{n}",
        phase="bootstrap",
        source_id=SOURCE_ID,
        reason=reason,
        outcome=outcome,
        **extra,
    )


def _post_json(url: str, payload: dict) -> tuple[int, bytes, str | None]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(http2=False, follow_redirects=True, timeout=60.0) as client:
            r = client.post(url, headers=headers, json=payload)
        return r.status_code, r.content, None if r.status_code == 200 else f"http_{r.status_code}"
    except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
        return 0, b"", type(e).__name__


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _pdf_urls_from_html(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in PDF_HREF_RE.findall(html):
        urls.add(_normalize_url(href, base_url))
    urls.update(SHEPHERD_RE.findall(html))
    return {u for u in urls if "fdic.gov" in urllib.parse.urlparse(u).netloc.lower()}


def _pdf_urls_from_json(obj: object) -> set[str]:
    urls: set[str] = set()
    if isinstance(obj, dict):
        for value in obj.values():
            urls.update(_pdf_urls_from_json(value))
    elif isinstance(obj, list):
        for value in obj:
            urls.update(_pdf_urls_from_json(value))
    elif isinstance(obj, str):
        if ".pdf" in obj.lower() or "servlet.shepherd/document/download" in obj.lower():
            url = obj.replace("&amp;", "&")
            if url.startswith("/"):
                url = f"https://orders.fdic.gov{url}"
            if url.startswith("http"):
                urls.add(url)
    return urls


def _download_name(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    name = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if not name:
        name = sha16(url.encode("utf-8"))
    if not name.lower().endswith(".pdf"):
        name = f"{name}.pdf"
    return name


def _write_pdf(url: str, doc_dir) -> tuple[bool, str]:
    fname = _download_name(url)
    slice_key = f"pdf={fname}"
    if already_done(LAYER, SOURCE_ID, slice_key):
        return True, "already_done"
    pr = http_get(url, timeout=180.0, max_retries=1)
    if pr.error or pr.status != 200:
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                        retrieved_at=now_iso(), url=url,
                        integrity_reason=pr.error or f"http_{pr.status}"), LAYER)
        return False, pr.error or f"http_{pr.status}"
    ok, reason = pdf_integrity_ok(pr.content)
    if not ok:
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                        retrieved_at=now_iso(), url=url, bytes=len(pr.content),
                        integrity_reason=reason), LAYER)
        return False, reason
    out = doc_dir / fname
    write_bytes(out, pr.content)
    append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                    retrieved_at=now_iso(), url=url, bytes=len(pr.content),
                    sha16=sha16(pr.content), md5=md5(pr.content)), LAYER)
    return True, "ok"


def _try_rung1_salesforce() -> set[str]:
    urls: set[str] = set()
    payload = {
        "startDate": WINDOW_START.isoformat(),
        "endDate": WINDOW_END.isoformat(),
        "pageSize": 200,
        "pageNumber": 1,
    }
    status, content, error = _post_json(SALESFORCE_APEX, payload)
    if status == 200:
        try:
            urls.update(_pdf_urls_from_json(json.loads(content)))
        except Exception:
            pass
    for ix in [LEGACY_DATASET, SALESFORCE_SOQL]:
        r = http_get(ix, timeout=60.0, max_retries=1)
        if not r.error and r.status == 200:
            try:
                urls.update(_pdf_urls_from_json(json.loads(r.content)))
            except Exception:
                urls.update(_pdf_urls_from_html(r.content.decode("utf-8", errors="replace"), ix))
    outcome = "success" if urls else "failed"
    _log_rung(1, "orders.fdic.gov_salesforce_api_probe", outcome, urls_found=len(urls), last_error=error)
    return urls


def _try_rung2_official_archives() -> set[str]:
    urls: set[str] = set()
    release_pages: set[str] = set()
    for ix in OFFICIAL_ARCHIVE_URLS:
        r = http_get(ix, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        urls.update(_pdf_urls_from_html(html, ix))
        for href in FDIC_RELEASE_RE.findall(html):
            if re.search(r"enforcement-(actions|orders)|makes-public.*enforcement", href, re.I):
                release_pages.add(_normalize_url(href, ix))
    for year in range(WINDOW_START.year, WINDOW_END.year + 1):
        ix = f"https://www.fdic.gov/news/press-releases/{year}/"
        r = http_get(ix, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        for href in FDIC_RELEASE_RE.findall(html):
            if re.search(r"enforcement-(actions|orders)|makes-public.*enforcement", href, re.I):
                release_pages.add(_normalize_url(href, ix))
    for page_url in sorted(release_pages):
        r = http_get(page_url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        urls.update(_pdf_urls_from_html(html, page_url))
        for href in PRESS_RELEASE_ORDER_RE.findall(html):
            orders_url = _normalize_url(href, page_url)
            orr = http_get(orders_url, timeout=60.0, max_retries=1)
            if not orr.error and orr.status == 200:
                urls.update(_pdf_urls_from_html(orr.content.decode("utf-8", errors="replace"), orders_url))
    outcome = "success" if urls else "failed"
    _log_rung(2, "fdic_official_archive_and_press_release_pages", outcome,
              urls_found=len(urls), release_pages=len(release_pages))
    return urls


def _try_rung3_wayback() -> set[str]:
    urls: set[str] = set()
    r = http_get(WAYBACK_CDX, timeout=120.0, max_retries=1)
    if not r.error and r.status == 200:
        try:
            rows = json.loads(r.content)
            for row in rows[1:]:
                if len(row) < 3:
                    continue
                timestamp = row[1]
                original = row[2]
                if "servlet.shepherd/document/download" in original or original.lower().endswith(".pdf"):
                    urls.add(f"https://web.archive.org/web/{timestamp}id_/{original}")
        except Exception:
            pass
    outcome = "success" if urls else "failed"
    _log_rung(3, "wayback_cdx_orders_fdic_shepherd_downloads", outcome, urls_found=len(urls))
    return urls


def _try_rung4_github() -> set[str]:
    urls: set[str] = set()
    r = http_get(GITHUB_SEARCH, timeout=60.0, max_retries=1)
    if not r.error and r.status == 200:
        try:
            urls.update(_pdf_urls_from_json(json.loads(r.content)))
        except Exception:
            pass
    outcome = "success" if urls else "failed"
    _log_rung(4, "official_fdicgov_github_code_search", outcome, urls_found=len(urls))
    return urls


def _try_rung5_bankfind() -> set[str]:
    urls: set[str] = set()
    for endpoint in BANKFIND_ENDPOINTS:
        r = http_get(endpoint, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        try:
            urls.update(_pdf_urls_from_json(json.loads(r.content)))
        except Exception:
            urls.update(_pdf_urls_from_html(r.content.decode("utf-8", errors="replace"), endpoint))
    outcome = "success" if urls else "failed"
    _log_rung(5, "banks_data_fdic_api_endpoint_variants", outcome, urls_found=len(urls))
    return urls


def _try_rung6_known_patterns() -> set[str]:
    urls = set(SEED_DOWNLOAD_URLS)
    _log_rung(6, "known_public_orders_fdic_shepherd_download_pattern", "success_seeded",
              urls_found=len(urls))
    return urls


def _record_final_skip() -> None:
    detail = (
        "orders.fdic.gov is a Salesforce Lightning application; direct API, official archive, "
        "Wayback CDX, FDIC GitHub, BankFind, and known direct-download pattern attempts "
        "did not produce a PDF from this run environment."
    )
    write_decision(
        decision="fallback_rung_7",
        phase="bootstrap",
        source_id=SOURCE_ID,
        skip_reason="source_unreachable_after_fallbacks",
        skip_reason_detail=detail,
        date=now_iso()[:10],
        outcome="skip",
    )
    append_manifest(ManifestEntry(
        source_id=SOURCE_ID,
        slice_key="bulk=2018-01_2026-04",
        status="skip",
        retrieved_at=now_iso(),
        url="https://orders.fdic.gov/s/",
        integrity_reason="source_unreachable_after_fallbacks",
        extra={
            "skip_reason": "source_unreachable_after_fallbacks",
            "skip_reason_detail": detail,
        },
    ), LAYER)


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "fdic_enforcement"
    ds_dir = DATASETS_ROOT / LAYER / "fdic_enforcement"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    pdf_urls: set[str] = set()
    for rung in (
        _try_rung1_salesforce,
        _try_rung2_official_archives,
        _try_rung3_wayback,
        _try_rung4_github,
        _try_rung5_bankfind,
        _try_rung6_known_patterns,
    ):
        pdf_urls.update(rung())

    write_text(
        ds_dir / "candidate_pdf_urls.json",
        json.dumps(sorted(pdf_urls), indent=2, ensure_ascii=False),
    )

    n_ok = 0
    n_fail = 0
    for pdf_url in sorted(pdf_urls):
        ok, reason = _write_pdf(pdf_url, doc_dir)
        if not ok:
            n_fail += 1
            continue
        if reason != "already_done":
            n_ok += 1

    if n_ok == 0:
        _record_final_skip()
    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                         pdf_candidates=len(pdf_urls), pdf_ok=n_ok, pdf_fail=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
