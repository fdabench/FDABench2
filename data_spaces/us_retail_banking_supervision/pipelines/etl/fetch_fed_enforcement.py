from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_jsonl, write_text, already_done, write_decision,
)

SOURCE_ID = "fed_enforcement"
LAYER = "enforcement_action"
WINDOW_START = date(2018, 1, 1)
WINDOW_END = date(2026, 4, 30)

CSV_URL = "https://www.federalreserve.gov/supervisionreg/files/enforcementactions.csv"
JSON_URLS = [
    "https://www.federalreserve.gov/supervisionreg/ea-cms-recent.json",
    "https://www.federalreserve.gov/supervisionreg/ea-old.json",
]

INDEX_URLS = [
    "https://www.federalreserve.gov/supervisionreg/enforcementactions.htm",
    "https://www.federalreserve.gov/supervisionreg/enforcement-actions.htm",
    "https://www.federalreserve.gov/supervisionreg/enforcement-archive.htm",
    "https://www.federalreserve.gov/apps/enforcementactions/search.aspx",
] + [
    f"https://www.federalreserve.gov/supervisionreg/enforcementactions/enforcement{y}.htm"
    for y in range(2018, 2027)
 ] + [
    f"https://www.federalreserve.gov/newsevents/pressreleases/enforcement{y}.htm"
    for y in range(2018, 2027)
 ] + [
    f"https://www.federalreserve.gov/newsevents/pressreleases/{y}-enforcement.htm"
    for y in range(2018, 2027)
 ] + [
    f"https://www.federalreserve.gov/newsevents/pressreleases/{y}-all.htm"
    for y in range(2018, 2027)
]

PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
DETAIL_HREF_RE = re.compile(
    r'href=["\']([^"\']*(?:/supervisionreg/enforcementactions/|/newsevents/pressreleases/)[^"\']*(?:enforcement|Enforcement)[^"\']+\.htm)["\']',
    re.IGNORECASE,
)


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _is_enforcement_pdf(url: str, context: str = "") -> bool:
    low = url.lower()
    name = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1].lower()
    return (
        "enforcement" in low
        or "/supervisionreg/files/enf" in low
        or "/newsevents/pressreleases/files/enf" in low
        or name.startswith("enf")
        or "enforcement action" in context.lower()
    )


def _extract_pdf_urls(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for match in PDF_HREF_RE.finditer(html):
        href = match.group(1)
        start = max(0, match.start() - 300)
        end = min(len(html), match.end() + 300)
        url = _normalize_url(href, base_url)
        if "federalreserve.gov" in urllib.parse.urlparse(url).netloc.lower() and (
            _is_enforcement_pdf(url, html[start:end])
            or "enforcement" in base_url.lower()
        ):
            urls.add(url)
    for href in re.findall(r'https?://[^\s"\'<>]+\.pdf(?:\?[^\s"\'<>]+)?', html, re.I):
        url = href.replace("&amp;", "&")
        if "federalreserve.gov" in urllib.parse.urlparse(url).netloc.lower() and (
            _is_enforcement_pdf(url) or "enforcement" in base_url.lower()
        ):
            urls.add(url)
    return urls


def _extract_detail_urls(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in DETAIL_HREF_RE.findall(html):
        url = _normalize_url(href, base_url)
        if "federalreserve.gov" in urllib.parse.urlparse(url).netloc.lower():
            urls.add(url)
    return urls


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    value = value.strip()
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _row_url(row: dict[str, object]) -> str:
    for key in ("URL", "url", "Url", "Link", "link"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _row_effective_date(row: dict[str, object]) -> date | None:
    for key in ("Effective Date", "effectiveDate", "effective_date", "EffectiveDate"):
        value = row.get(key)
        if isinstance(value, str):
            parsed = _parse_iso_date(value)
            if parsed:
                return parsed
    return None


def _collect_csv_candidates(ds_dir) -> tuple[set[str], set[str]]:
    pdf_urls: set[str] = set()
    detail_urls: set[str] = set()
    rows_out: list[dict[str, object]] = []

    r = http_get(CSV_URL, timeout=120.0, max_retries=2)
    if r.error or r.status != 200:
        write_decision(
            decision="fallback",
            source_id=SOURCE_ID,
            reason="fed_enforcement_csv_unavailable",
            outcome="failed",
            url=CSV_URL,
            error=r.error or f"http_{r.status}",
        )
        return pdf_urls, detail_urls

    text = r.content.decode("utf-8-sig", errors="replace")
    write_text(ds_dir / "enforcementactions.csv", text)
    for row in csv.DictReader(io.StringIO(text)):
        effective_date = _row_effective_date(row)
        if not effective_date or not (WINDOW_START <= effective_date <= WINDOW_END):
            continue
        href = _row_url(row)
        if not href:
            continue
        url = _normalize_url(href, CSV_URL)
        parsed = urllib.parse.urlparse(url)
        if not parsed.netloc.lower().endswith("federalreserve.gov"):
            continue
        rec = dict(row)
        rec["source_url"] = url
        rows_out.append(rec)
        if parsed.path.lower().endswith(".pdf"):
            pdf_urls.add(url)
        else:
            detail_urls.add(url)

    write_jsonl(ds_dir / "enforcementactions_window.jsonl", rows_out)
    write_decision(
        decision="source_probe",
        source_id=SOURCE_ID,
        reason="fed_enforcement_live_csv",
        outcome="success",
        csv_rows_window=len(rows_out),
        direct_pdf_urls=len(pdf_urls),
        detail_urls=len(detail_urls),
    )
    return pdf_urls, detail_urls


def _collect_json_candidates(ds_dir) -> tuple[set[str], set[str]]:
    pdf_urls: set[str] = set()
    detail_urls: set[str] = set()
    for url in JSON_URLS:
        r = http_get(url, timeout=120.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        try:
            data = json.loads(r.content)
        except Exception:
            continue
        write_text(ds_dir / f"{urllib.parse.urlparse(url).path.rsplit('/', 1)[-1]}", json.dumps(data, indent=2))
        rows = data if isinstance(data, list) else data.get("data", []) if isinstance(data, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            effective_date = _row_effective_date(row)
            if effective_date and not (WINDOW_START <= effective_date <= WINDOW_END):
                continue
            href = _row_url(row)
            if not href:
                continue
            normalized = _normalize_url(href, url)
            if not urllib.parse.urlparse(normalized).netloc.lower().endswith("federalreserve.gov"):
                continue
            if urllib.parse.urlparse(normalized).path.lower().endswith(".pdf"):
                pdf_urls.add(normalized)
            else:
                detail_urls.add(normalized)
    return pdf_urls, detail_urls


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "fed_enforcement"
    ds_dir = DATASETS_ROOT / LAYER / "fed_enforcement"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    pdf_urls: set[str] = set()
    detail_urls: set[str] = set()
    csv_pdf_urls, csv_detail_urls = _collect_csv_candidates(ds_dir)
    pdf_urls.update(csv_pdf_urls)
    detail_urls.update(csv_detail_urls)

    json_pdf_urls, json_detail_urls = _collect_json_candidates(ds_dir)
    pdf_urls.update(json_pdf_urls)
    detail_urls.update(json_detail_urls)

    for ix in INDEX_URLS:
        r = http_get(ix, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        pdf_urls.update(_extract_pdf_urls(html, ix))
        detail_urls.update(_extract_detail_urls(html, ix))

    for detail_url in sorted(detail_urls):
        r = http_get(detail_url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            continue
        html = r.content.decode("utf-8", errors="replace")
        pdf_urls.update(_extract_pdf_urls(html, detail_url))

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

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_pdf_links",
            skip_reason_detail="Federal Reserve enforcement index/archive/detail pages produced no downloadable PDFs in this run.",
            date=now_iso()[:10],
        )
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0 if n_ok > 0 else 0


if __name__ == "__main__":
    raise SystemExit(run())
