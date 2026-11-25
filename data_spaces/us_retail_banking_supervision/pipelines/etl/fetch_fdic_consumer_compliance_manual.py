from __future__ import annotations

import re
import urllib.parse
from html import unescape

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    html_integrity_ok, logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, already_done, write_decision,
)

SOURCE_ID = "fdic_consumer_compliance_manual"
LAYER = "supervisory_doc"
HUB_URL = "https://www.fdic.gov/resources/supervision-and-examinations/consumer-compliance-examination-manual/"
PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
SECTION_HREF_RE = re.compile(
    r'href=["\'](/consumer-compliance-examination-manual/[^"\']+)["\']',
    re.IGNORECASE,
)
FALLBACK_URLS = [
    HUB_URL,
    "https://www.fdic.gov/resources/supervision-and-examinations/consumer-compliance-examination-manual/documents/5/v-11-1.pdf",
    "https://www.fdic.gov/resources/supervision-and-examinations/consumer-compliance-examination-manual/documents/compliance-examination-manual.pdf",
    "https://www.fdic.gov/regulations/compliance/manual/ComplianceExaminationManual.pdf",
    "https://www.fdic.gov/system/files/2024-06/compliance-examination-manual.pdf",
    "https://www.fdic.gov/system/files/2024-06/complianceexaminationmanual.pdf",
]


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _slug_for_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    slug = parsed.path.strip("/").replace("/", "_")
    return slug or "manual"


def _write_html(url: str, html: str, doc_dir) -> bool:
    fname = f"{_slug_for_url(url)}.html"
    slice_key = f"html={fname}"
    if already_done(LAYER, SOURCE_ID, slice_key):
        return True
    data = html.encode("utf-8")
    ok, reason = html_integrity_ok(data, min_visible_bytes=2048)
    if not ok:
        append_manifest(ManifestEntry(
            source_id=SOURCE_ID,
            slice_key=slice_key,
            status="fail",
            retrieved_at=now_iso(),
            url=url,
            bytes=len(data),
            integrity_reason=reason,
        ), LAYER)
        return False
    out = doc_dir / "html" / fname
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    append_manifest(ManifestEntry(
        source_id=SOURCE_ID,
        slice_key=slice_key,
        status="ok",
        retrieved_at=now_iso(),
        url=url,
        bytes=len(data),
        sha16=sha16(data),
        md5=md5(data),
    ), LAYER)
    return True


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "fdic_consumer_compliance_manual"
    doc_dir.mkdir(parents=True, exist_ok=True)

    r = http_get(HUB_URL, timeout=60.0, max_retries=1)
    if r.error or r.status != 200:
        detail = f"FDIC manual hub unavailable: {r.error or f'http_{r.status}'}"
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable",
            skip_reason_detail=detail,
            date=now_iso()[:10],
        )
        append_manifest(ManifestEntry(
            source_id=SOURCE_ID,
            slice_key="manual=toc",
            status="skip",
            retrieved_at=now_iso(),
            url=HUB_URL,
            integrity_reason="source_unreachable",
            extra={"skip_reason": "source_unreachable", "skip_reason_detail": detail},
        ), LAYER)
        append_bootstrap_log(SOURCE_ID, "partial", reason=detail)
        return 0
    html = r.content.decode("utf-8", errors="replace")
    n_ok = 0
    n_fail = 0
    if _write_html(HUB_URL, html, doc_dir):
        n_ok += 1
    else:
        n_fail += 1

    section_urls = sorted({
        _normalize_url(unescape(href), HUB_URL).split("#", 1)[0]
        for href in SECTION_HREF_RE.findall(html)
    })
    section_urls = [
        u for u in section_urls
        if urllib.parse.urlparse(u).netloc.lower().endswith("fdic.gov")
    ]
    for page_url in section_urls:
        slice_key = f"html={_slug_for_url(page_url)}.html"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        sr = http_get(page_url, timeout=120.0, max_retries=2)
        if sr.error or sr.status != 200:
            append_manifest(ManifestEntry(
                source_id=SOURCE_ID,
                slice_key=slice_key,
                status="fail",
                retrieved_at=now_iso(),
                url=page_url,
                integrity_reason=sr.error or f"http_{sr.status}",
            ), LAYER)
            n_fail += 1
            continue
        section_html = sr.content.decode("utf-8", errors="replace")
        if _write_html(page_url, section_html, doc_dir):
            n_ok += 1
        else:
            n_fail += 1

    pdf_urls = sorted({
        _normalize_url(href, HUB_URL)
        for href in PDF_HREF_RE.findall(html)
        if urllib.parse.urlparse(_normalize_url(href, HUB_URL)).netloc.lower().endswith("fdic.gov")
    })
    pdf_urls = sorted(set(pdf_urls) | {u for u in FALLBACK_URLS if u.lower().endswith(".pdf")})
    logger.info("[%s] %d candidate PDFs from manual TOC", SOURCE_ID, len(pdf_urls))

    for pdf_url in pdf_urls:
        fname = pdf_url.rsplit("/", 1)[-1]
        slice_key = f"pdf={fname}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        pr = http_get(pdf_url, timeout=180.0)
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

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_pdf_links",
            skip_reason_detail="FDIC consumer compliance manual TOC produced no downloadable chapter PDFs in this run.",
            date=now_iso()[:10],
        )
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
