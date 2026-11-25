from __future__ import annotations

import json
import os
import re
import urllib.parse

import httpx

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done, write_decision, USER_AGENT,
)

SOURCE_ID = "credit_card_court_filings"
LAYER = "judicial_opinion"

SEARCH_QUERIES = [
    'Chamber of Commerce CFPB Late Fee',
    '4:24-cv-00213',
    'credit card late fee CFPB',
]
CL_SEARCH = "https://www.courtlistener.com/api/rest/v3/search/"
PUBLIC_DOCKET_URLS = [
    "https://www.uschamber.com/cases/consumer-protection/cfpb-late-fees-rule",
    "https://www.courtlistener.com/docket/68319595/chamber-of-commerce-of-the-united-states-of-america-v-consumer-financial/",
    "https://www.courtlistener.com/docket/68354833/chamber-of-commerce-of-the-united-states-of-america-v-consumer-financial/",
    "https://www.courtlistener.com/docket/67645176/chamber-of-commerce-of-the-united-states-v-consumer-financial-protection/",
    "https://www.courtlistener.com/?q=CFPB+late+fee+&type=r&order_by=score+desc",
    "https://clearinghouse.net/case/46992/",
    "https://www.uschamber.com/cases/consumer-protection/cfpb-late-fees-rule",
    "https://www.uschamber.com/cases/consumer-protection/chamber-of-commerce-v-cfpb",
    "https://www.uschamber.com/assets/documents/District-Court-Order-Granting-PI.pdf",
    "https://www.uschamber.com/assets/documents/Order-Chamber-v.-CFPB-N.D.-Tex.pdf",
    "https://www.uschamber.com/assets/documents/Order-and-Final-Judgment-Chamber-v.-CFPB-N.D.-Tex.pdf",
]
PDF_HREF_RE = re.compile(
    r'href=["\']([^"\']*(?:\.pdf|/recap/[^"\']+|/download/[^"\']+|/case-document/[^"\']+)[^"\']*)["\']',
    re.IGNORECASE,
)
DOCKET_HREF_RE = re.compile(r'href=["\'](/docket/\d+/[^"\']+/)["\']', re.IGNORECASE)


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _pdf_urls_from_html(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in PDF_HREF_RE.findall(html):
        url = _normalize_url(href, base_url)
        parsed = urllib.parse.urlparse(url)
        if parsed.netloc.endswith("courtlistener.com") and (
            parsed.path.lower().endswith(".pdf")
            or "/recap/" in parsed.path.lower()
            or "/download/" in parsed.path.lower()
        ):
            urls.add(url)
        elif parsed.netloc.endswith(("uschamber.com", "clearinghouse.net", "aba.com", "cases.justia.com")) and (
            parsed.path.lower().endswith(".pdf")
            or "/case-document/" in parsed.path.lower()
            or "/download/" in parsed.path.lower()
        ):
            urls.add(url)
    return urls


def _docket_urls_from_html(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in DOCKET_HREF_RE.findall(html):
        url = _normalize_url(href, base_url)
        if "courtlistener.com" in urllib.parse.urlparse(url).netloc.lower():
            urls.add(url)
    return urls


def _public_page_candidates(doc_dir) -> tuple[list[dict], set[str]]:
    records: list[dict] = []
    pdf_urls: set[str] = set()
    docket_urls: set[str] = set()
    for url in PUBLIC_DOCKET_URLS:
        if url.lower().endswith(".pdf"):
            pdf_urls.add(url)
            records.append({"url": url, "pdf_links": 1})
            continue
        r = http_get(url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        slug = urllib.parse.urlparse(url).path.strip("/").replace("/", "_") or "courtlistener_search"
        write_text(doc_dir / f"{slug}.html", html)
        pdf_urls.update(_pdf_urls_from_html(html, url))
        docket_urls.update(_docket_urls_from_html(html, url))
        records.append({"url": url, "pdf_links": len(pdf_urls)})
    for url in sorted(docket_urls):
        r = http_get(url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        slug = urllib.parse.urlparse(url).path.strip("/").replace("/", "_")
        write_text(doc_dir / f"{slug}.html", html)
        before = len(pdf_urls)
        pdf_urls.update(_pdf_urls_from_html(html, url))
        records.append({"url": url, "pdf_links": len(pdf_urls) - before})
    return records, pdf_urls


def _api_token_candidates() -> list[dict]:
    token = os.environ.get("CL_API_TOKEN")
    if not token:
        return []
    aggregated_results = []
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Authorization": f"Token {token}",
    }
    for q in SEARCH_QUERIES:
        params = {"q": q, "type": "r", "order_by": "dateFiled desc"}
        url = f"{CL_SEARCH}?{urllib.parse.urlencode(params)}"
        try:
            with httpx.Client(http2=False, follow_redirects=True, timeout=60.0) as client:
                r = client.get(url, headers=headers)
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
            continue
        if r.status_code != 200:
            continue
        try:
            data = r.json()
            aggregated_results.extend(data.get("results", []))
        except Exception:
            continue
    return aggregated_results


def _record_auth_skip() -> None:
    detail = (
        "CourtListener API requires free token at https://www.courtlistener.com/sign-in/ "
        "— set CL_API_TOKEN env var"
    )
    write_decision(
        decision="skip",
        source_id=SOURCE_ID,
        skip_reason="auth_required",
        skip_reason_detail=detail,
        date=now_iso()[:10],
    )
    append_manifest(ManifestEntry(
        source_id=SOURCE_ID,
        slice_key="courtlistener=late_fee_litigation",
        status="skip",
        retrieved_at=now_iso(),
        url=PUBLIC_DOCKET_URLS[0],
        integrity_reason="auth_required",
        extra={"skip_reason": "auth_required", "skip_reason_detail": detail},
    ), LAYER)


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "credit_card_late_fee_litigation"
    ds_dir = DATASETS_ROOT / LAYER / "credit_card_late_fee_litigation"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    public_records, public_pdf_urls = _public_page_candidates(doc_dir)
    aggregated_results = [{"download_url": u, "absolute_url": u} for u in sorted(public_pdf_urls)]
    if not aggregated_results:
        aggregated_results = _api_token_candidates()

    seen: set = set()
    unique = []
    for item in aggregated_results:
        k = item.get("id") or item.get("absolute_url")
        if k in seen:
            continue
        seen.add(k)
        unique.append(item)

    logger.info("[%s] %d unique court records", SOURCE_ID, len(unique))
    write_text(
        ds_dir / "search_results.json",
        json.dumps({"public_pages": public_records, "records": unique}, indent=2, ensure_ascii=False),
    )

    n_ok = 0
    n_fail = 0
    for item in unique:
        download_url = item.get("download_url") or item.get("filepath_local")
        if not download_url:
            continue
        if not download_url.startswith("http"):
            download_url = f"https://www.courtlistener.com{download_url}"
        fname = download_url.rsplit("/", 1)[-1].split("?")[0]
        if not fname:
            continue
        slice_key = f"file={fname}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        pr = http_get(download_url, timeout=120.0)
        if pr.error or pr.status != 200:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=download_url,
                            integrity_reason=pr.error or f"http_{pr.status}"), LAYER)
            n_fail += 1
            continue
        if fname.endswith(".pdf"):
            ok, reason = pdf_integrity_ok(pr.content)
            if not ok:
                append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                                retrieved_at=now_iso(), url=download_url, bytes=len(pr.content),
                                integrity_reason=reason), LAYER)
                n_fail += 1
                continue
        out = doc_dir / fname
        write_bytes(out, pr.content)
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                        retrieved_at=now_iso(), url=download_url, bytes=len(pr.content),
                        sha16=sha16(pr.content), md5=md5(pr.content)), LAYER)
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        records=len(unique), pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0 and not os.environ.get("CL_API_TOKEN"):
        _record_auth_skip()
    logger.info("[%s] done — records=%d pdf_ok=%d", SOURCE_ID, len(unique), n_ok)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
