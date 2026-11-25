from __future__ import annotations

import json
import re
import csv
import io
import urllib.parse
from datetime import date

import httpx

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done, write_decision, USER_AGENT,
)

SOURCE_ID = "occ_enforcement"
LAYER = "enforcement_action"
SEARCH_URL = "https://apps.occ.gov/EASearch/api/AdvancedSearch"
ALL_ACTIONS_URL = "https://apps.occ.gov/EASearch/api/WebSearch/Actions"
HTML_SEARCH_URL = "https://apps.occ.gov/EASearch/Search"
TABLE_URL = "https://apps.occ.gov/EASearch/Search/Table"
INDEX_URL = "https://www.occ.gov/topics/laws-regulations/enforcement-actions/index-enforcement-actions.html"

WINDOW_START = "2018-01-01"
WINDOW_END = "2026-04-30"


PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
CSV_HREF_RE = re.compile(r'href=["\']([^"\']+\.csv(?:\?[^"\']*)?)["\']', re.IGNORECASE)
DOC_TOKEN_RE = re.compile(r"\b(?:AA|OCC-AA|CE|EC|NE|SO|WE|EA|ENF)-[A-Z]{2,4}-\d{4}-\d{1,4}\b|\b\d{4}-\d{3}\b")
WINDOW_YEAR_RE = re.compile(r"\b(?:2018|2019|202[0-6])\b")


def _normalize_url(href: str, base: str) -> str:
    href = href.replace("&amp;", "&")
    return urllib.parse.urljoin(base, href)


def _parse_iso_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _date_in_window(row: dict[str, object]) -> bool:
    for key in ("CompleteDate", "IssuedDate", "IssueDate", "ActionDate", "Date"):
        parsed = _parse_iso_date(row.get(key))
        if parsed:
            return date.fromisoformat(WINDOW_START) <= parsed <= date.fromisoformat(WINDOW_END)
    return False


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    return False


def _doc_number_to_pdf_url(doc_number: object) -> str | None:
    if not isinstance(doc_number, str):
        return None
    doc_number = doc_number.strip()
    if not doc_number:
        return None
    quoted = urllib.parse.quote(doc_number, safe="-_.ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
    return f"https://www.occ.gov/static/enforcement-actions/ea{quoted}.pdf"


def _post_json(url: str, body: dict) -> tuple[int, bytes, str | None]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    try:
        with httpx.Client(http2=False, follow_redirects=True, timeout=60.0) as client:
            r = client.post(url, headers=headers, json=body)
        return r.status_code, r.content, None if r.status_code == 200 else f"http_{r.status_code}"
    except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
        return 0, b"", type(e).__name__


def _pdf_urls_from_value(value: object, base_url: str) -> set[str]:
    urls: set[str] = set()
    if isinstance(value, dict):
        lower = {str(k).lower(): v for k, v in value.items()}
        for v in value.values():
            urls.update(_pdf_urls_from_value(v, base_url))
        doc_id = (
            lower.get("documentid")
            or lower.get("document_id")
            or lower.get("documentkey")
            or lower.get("docid")
        )
        if doc_id and re.fullmatch(r"[A-Za-z0-9_-]+", str(doc_id)):
            urls.add(f"https://apps.occ.gov/EASearch/Documents/{doc_id}.pdf")
        return urls
    if isinstance(value, list):
        for v in value:
            urls.update(_pdf_urls_from_value(v, base_url))
        return urls
    if not isinstance(value, str):
        return urls
    for href in re.findall(r'https?://[^\s"\'<>]+\.pdf(?:\?[^\s"\'<>]+)?', value, re.I):
        urls.add(href.replace("&amp;", "&"))
    if value.lower().endswith(".pdf"):
        urls.add(_normalize_url(value, base_url))
    return urls


def _pdf_urls_from_html(html: str, base_url: str) -> set[str]:
    urls: set[str] = set()
    for href in PDF_HREF_RE.findall(html):
        urls.add(_normalize_url(href, base_url))
    for href in re.findall(r'https?://[^\s"\'<>]+\.pdf(?:\?[^\s"\'<>]+)?', html, re.I):
        urls.add(href.replace("&amp;", "&"))
    return {u for u in urls if "occ.gov" in urllib.parse.urlparse(u).netloc.lower()}


def _pdf_urls_from_occ_table(html: str, base_url: str) -> set[str]:
    urls = _pdf_urls_from_html(html, base_url)
    for match in DOC_TOKEN_RE.finditer(html):
        start = max(0, match.start() - 250)
        end = min(len(html), match.end() + 250)
        context = html[start:end]
        if not WINDOW_YEAR_RE.search(context):
            continue
        token = match.group(0)
        urls.add(f"https://occ.gov/static/enforcement-actions/ea{token}.pdf")
    return urls


def _search_page(skip: int, top: int = 500) -> list[dict] | None:
    body = {
        "Skip": skip,
        "Top": top,
        "StartDate": WINDOW_START,
        "EndDate": WINDOW_END,
        "SortBy": "IssuedDate",
        "SortOrder": "desc",
    }
    status, content, error = _post_json(SEARCH_URL, body)
    if error or status != 200:
        return None
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return data
        return data.get("Results") or data.get("results") or data.get("data") or []
    except Exception:
        return None


def _walk_json_api() -> set[str]:
    pdf_links: set[str] = set()
    skip = 0
    while skip < 5000:
        rows = _search_page(skip)
        if rows is None:
            break
        if not rows:
            break
        pdf_links.update(_pdf_urls_from_value(rows, SEARCH_URL))
        skip += len(rows)
        if len(rows) < 500:
            break
    return pdf_links


def _walk_actions_api(ds_dir) -> set[str]:
    pdf_links: set[str] = set()
    r = http_get(ALL_ACTIONS_URL, timeout=240.0, max_retries=2, rate_limit_s=0.0)
    if r.error or r.status != 200:
        write_decision(
            decision="fallback",
            source_id=SOURCE_ID,
            reason="occ_easearch_all_actions_api_unavailable",
            outcome="failed",
            url=ALL_ACTIONS_URL,
            error=r.error or f"http_{r.status}",
        )
        return pdf_links
    try:
        data = json.loads(r.content)
    except Exception as exc:
        write_decision(
            decision="fallback",
            source_id=SOURCE_ID,
            reason="occ_easearch_all_actions_json_parse",
            outcome="failed",
            url=ALL_ACTIONS_URL,
            error=type(exc).__name__,
        )
        return pdf_links

    write_text(ds_dir / "eas_actions.json", json.dumps(data, indent=2, ensure_ascii=False))
    rows = data if isinstance(data, list) else data.get("Results") or data.get("results") or data.get("data") or []
    window_rows: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict) or not _date_in_window(row):
            continue
        window_rows.append(row)
        for doc_key, flag_key in (
            ("DocumentNumber", "HasPdf"),
            ("TerminationDocumentNumber", "HasTerminationPdf"),
        ):
            if row.get(doc_key) and (_truthy(row.get(flag_key)) or doc_key == "DocumentNumber"):
                pdf_url = _doc_number_to_pdf_url(row.get(doc_key))
                if pdf_url:
                    pdf_links.add(pdf_url)

    write_text(ds_dir / "eas_actions_window.json", json.dumps(window_rows, indent=2, ensure_ascii=False))
    write_decision(
        decision="source_probe",
        source_id=SOURCE_ID,
        reason="occ_easearch_all_actions_api",
        outcome="success",
        rows_total=len(rows),
        rows_window=len(window_rows),
        pdf_urls=len(pdf_links),
    )
    return pdf_links


def _walk_csv_fallback() -> set[str]:
    pdf_links: set[str] = set()
    r = http_get(INDEX_URL, timeout=60.0, max_retries=1)
    if r.error or r.status != 200:
        return pdf_links
    html = r.content.decode("utf-8", errors="replace")
    pdf_links.update(_pdf_urls_from_html(html, INDEX_URL))
    csv_urls = sorted({_normalize_url(href, INDEX_URL) for href in CSV_HREF_RE.findall(html)})
    for csv_url in csv_urls:
        cr = http_get(csv_url, timeout=60.0, max_retries=1)
        if cr.error or cr.status != 200:
            continue
        text = cr.content.decode("utf-8-sig", errors="replace")
        for row in csv.DictReader(io.StringIO(text)):
            pdf_links.update(_pdf_urls_from_value(row, csv_url))
    return pdf_links


def _walk_table_fallback() -> set[str]:
    pdf_links: set[str] = set()
    seen_pages_without_results = 0
    for page in range(0, 40):
        params = {
            "acs": "",
            "cat": "",
            "isAdv": "false",
            "pg": str(page),
            "pgsz": "1000",
            "q": "",
            "srt": "108",
            "view": "Table",
        }
        url = f"{TABLE_URL}?{urllib.parse.urlencode(params)}"
        r = http_get(url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            break
        html = r.content.decode("utf-8", errors="replace")
        found = _pdf_urls_from_occ_table(html, url)
        pdf_links.update(found)
        if "total records" not in html.lower() and not found:
            seen_pages_without_results += 1
        else:
            seen_pages_without_results = 0
        if seen_pages_without_results >= 2:
            break
    return pdf_links


def run() -> int:
    doc_dir = DOCUMENTS_ROOT / LAYER / "occ_enforcement"
    ds_dir = DATASETS_ROOT / LAYER / "occ_enforcement"
    doc_dir.mkdir(parents=True, exist_ok=True)
    ds_dir.mkdir(parents=True, exist_ok=True)

    pdf_links = _walk_actions_api(ds_dir)
    pdf_links.update(_walk_json_api())

    html_url = (
        f"{HTML_SEARCH_URL}?searchType=advanced"
        f"&IssuedFromDate={WINDOW_START}&IssuedToDate={WINDOW_END}"
        f"&pageSize=500&pageNumber=1"
    )
    r = http_get(html_url, timeout=120.0, max_retries=1)
    if not r.error and r.status == 200:
        html = r.content.decode("utf-8", errors="replace")
        pdf_links.update(_pdf_urls_from_html(html, html_url))
    pdf_links.update(_walk_table_fallback())
    pdf_links.update(_walk_csv_fallback())
    pdf_links = sorted(pdf_links)

    logger.info("[%s] %d candidate PDFs from listing", SOURCE_ID, len(pdf_links))

    n_ok = 0
    n_fail = 0
    for pdf_url in pdf_links:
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

    status = "ok" if n_ok > 0 else "partial"
    if n_ok == 0:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_pdf_links",
            skip_reason_detail="OCC EASearch JSON POST, HTML search, and enforcement-actions CSV/index fallback produced no downloadable PDFs in this run.",
            date=now_iso()[:10],
        )
    append_bootstrap_log(SOURCE_ID, status, pdf_ok=n_ok, pdf_fail=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
