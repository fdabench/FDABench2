from __future__ import annotations

import re
import urllib.parse
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done, write_decision,
)

SOURCE_ID = "cfpb_advisory_opinions"
LAYER = "supervisory_doc"
INDEX_URLS = [
    "https://www.consumerfinance.gov/compliance/advisory-opinion-program/",
    "https://www.consumerfinance.gov/compliance/circulars/",
    "https://www.consumerfinance.gov/about-us/newsroom/?topics=director-chopra",
    "https://www.consumerfinance.gov/about-us/newsroom/?topics=chopra-statement",
]
FINAL_RULES_URL = "https://www.consumerfinance.gov/rules-policy/final-rules/"
PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
PAGE_HREF_RE = re.compile(
    r'href=["\']((?:/rules-policy/final-rules/|/compliance/circulars/|/about-us/newsroom/)[^?"\']+/)["\']',
    re.IGNORECASE,
)
RELEVANT_RE = re.compile(
    r"advisory opinion|advisory-opinion|consumer financial protection circular|"
    r"policy statement|policy-statement|director[’']?s statement|junk[- ]fee|"
    r"abusive acts|nsf|fair credit reporting|fcra|udaap|medical debt|"
    r"background screening|file disclosure",
    re.IGNORECASE,
)


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _collect_pdf_urls(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in PDF_HREF_RE.findall(html):
        url = _normalize_url(href, base_url)
        host = urllib.parse.urlparse(url).netloc.lower()
        if host.endswith("consumerfinance.gov") or host == "files.consumerfinance.gov":
            urls.add(url)
    return urls


def _collect_relevant_pages(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for match in PAGE_HREF_RE.finditer(html):
        href = match.group(1)
        start = max(0, match.start() - 500)
        end = min(len(html), match.end() + 500)
        context = html[start:end] + " " + href
        if RELEVANT_RE.search(context):
            urls.add(_normalize_url(href, base_url))
    return urls


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "cfpb_advisory_opinions"
    ds_dir = DATASETS_ROOT / LAYER / "cfpb_advisory_opinions"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    pdf_urls: set[str] = set()
    page_urls: set[str] = set()
    for ix in INDEX_URLS:
        r = http_get(ix, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            logger.warning("[%s] index fetch failed %s: %s", SOURCE_ID, ix, r.error)
            continue
        html = r.content.decode("utf-8", errors="replace")
        pdf_urls.update(_collect_pdf_urls(html, ix))
        page_urls.update(_collect_relevant_pages(html, ix))

    for page in range(1, 12):
        ix = f"{FINAL_RULES_URL}?page={page}"
        r = http_get(ix, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            break
        html = r.content.decode("utf-8", errors="replace")
        found = _collect_relevant_pages(html, ix)
        page_urls.update(found)
        if page > 1 and not found:
            break
        if "Next" not in html and "rel=\"next\"" not in html and "rel='next'" not in html:
            break

    for page_url in sorted(page_urls):
        r = http_get(page_url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        pdf_urls.update(_collect_pdf_urls(html, page_url))
        slug = urllib.parse.urlparse(page_url).path.strip("/").rsplit("/", 1)[-1]
        write_text(doc_dir / f"{slug}.html", html)

    logger.info("[%s] %d candidate PDFs", SOURCE_ID, len(pdf_urls))
    n_ok = 0
    n_fail = 0
    for pdf_url in sorted(pdf_urls):
        fname = pdf_url.rsplit("/", 1)[-1]
        slice_key = f"pdf={fname}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        pr = http_get(pdf_url, timeout=120.0)
        if pr.error or pr.status != 200:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=pdf_url,
                            integrity_reason=pr.error or f"http_{pr.status}"), LAYER)
            n_fail += 1
            continue
        ok, reason = pdf_integrity_ok(pr.content)
        if not ok:
            append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                            retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                            integrity_reason=reason), LAYER)
            n_fail += 1
            continue
        out = doc_dir / fname
        write_bytes(out, pr.content)
        append_manifest(ManifestEntry(source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                        retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                        sha16=sha16(pr.content), md5=md5(pr.content)), LAYER)
        n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok", pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_pdf_links",
            skip_reason_detail="CFPB advisory opinion, circular, final-rule, and newsroom pages produced no PDFs in this run.",
            date=now_iso()[:10],
        )
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
