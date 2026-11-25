from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done, write_decision,
)

SOURCE_ID = "cfpb_enforcement_actions"
LAYER = "enforcement_action"
INDEX_URL = "https://www.consumerfinance.gov/enforcement/actions/"
API_INDEXES = [
    "https://www.consumerfinance.gov/api/external/wagtail/v2/pages/?type=enforcement.EnforcementActionPage&fields=*&order=-initial_filing_date&limit=100",
    "https://www.consumerfinance.gov/api/external/wagtail/v2/pages/?type=v1.enforcement.EnforcementActionPage&fields=*&order=-initial_filing_date&limit=100",
]

WINDOW_START = date(2018, 1, 1)
WINDOW_END = date(2026, 4, 30)

PDF_HREF_RE = re.compile(r'href=["\']([^"\']+\.pdf(?:\?[^"\']*)?)["\']', re.IGNORECASE)
ACTION_LINK_RE = re.compile(r'href=["\'](/enforcement/actions/[^/?"\']+)/?["\']', re.IGNORECASE)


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


def _walk_index() -> list[dict]:
    for api_index in API_INDEXES:
        actions: list[dict] = []
        offset = 0
        while True:
            url = f"{api_index}&offset={offset}"
            r = http_get(url, timeout=60.0, max_retries=1)
            if r.error or r.status != 200:
                logger.warning("[%s] wagtail API failed offset=%d: %s", SOURCE_ID, offset, r.error)
                break
            try:
                data = json.loads(r.content)
            except Exception:
                break
            items = data.get("items", [])
            if not items:
                break
            actions.extend(items)
            meta = data.get("meta", {})
            total = meta.get("total_count", 0)
            if len(actions) >= total:
                break
            offset += len(items)
            if offset >= 3000:
                break
        if actions:
            return actions
    return []


def _walk_html_index() -> list[dict]:
    actions: dict[str, dict] = {}
    for page in range(1, 150):
        url = INDEX_URL if page == 1 else f"{INDEX_URL}?page={page}"
        r = http_get(url, timeout=60.0, max_retries=1)
        if r.error or r.status != 200:
            break
        html = r.content.decode("utf-8", errors="replace")
        paths = sorted(set(ACTION_LINK_RE.findall(html)))
        for path in paths:
            slug = path.rstrip("/").rsplit("/", 1)[-1]
            if slug:
                actions[slug] = {"meta": {"slug": slug, "html_url": _normalize_url(path + "/", url)}, "title": slug}
        if page > 1 and not paths:
            break
        if "Next" not in html and "rel=\"next\"" not in html and "rel='next'" not in html:
            break
    return list(actions.values())


def _fetch_action_page(slug: str) -> str | None:
    url = f"https://www.consumerfinance.gov/enforcement/actions/{slug}/"
    r = http_get(url, timeout=60.0, max_retries=1)
    if r.error or r.status != 200:
        return None
    return r.content.decode("utf-8", errors="replace")


def run() -> int:
    index_dir = DATASETS_ROOT / LAYER / "cfpb_enforcement"
    doc_dir = DOCUMENTS_ROOT / LAYER / "cfpb_enforcement"
    index_dir.mkdir(parents=True, exist_ok=True)
    doc_dir.mkdir(parents=True, exist_ok=True)
    index_path = index_dir / "index.jsonl"

    actions = _walk_index()
    if not actions:
        logger.info("[%s] falling back to paginated HTML index", SOURCE_ID)
        actions = _walk_html_index()

    logger.info("[%s] index — %d actions", SOURCE_ID, len(actions))
    with index_path.open("w", encoding="utf-8") as f:
        for a in actions:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")

    n_ok = 0
    n_fail = 0
    for a in actions:
        meta = a.get("meta") or {}
        slug = meta.get("slug") or a.get("title", "").lower().replace(" ", "-")
        if not slug:
            continue
        filing_date = a.get("initial_filing_date") or a.get("first_published_at", "")[:10]
        if filing_date:
            try:
                d = date.fromisoformat(filing_date)
                if d < WINDOW_START or d > WINDOW_END:
                    continue
            except Exception:
                pass

        slice_key = f"slug={slug}"
        page_url = meta.get("html_url") or f"{INDEX_URL}{slug}/"
        page_html = _fetch_action_page(slug)
        if not page_html:
            append_manifest(
                ManifestEntry(
                    source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                    retrieved_at=now_iso(), url=page_url,
                    integrity_reason="page_unavailable",
                ), LAYER,
            )
            n_fail += 1
            continue

        page_out = doc_dir / f"{slug}.html"
        write_text(page_out, page_html)

        pdf_urls = sorted(_extract_pdf_urls(page_html, page_url))
        for pdf_url in pdf_urls:
            pdf_name = pdf_url.rsplit("/", 1)[-1]
            pdf_slice = f"slug={slug}_pdf={pdf_name}"
            if already_done(LAYER, SOURCE_ID, pdf_slice):
                continue
            pr = http_get(pdf_url, timeout=120.0)
            if pr.error or pr.status != 200:
                append_manifest(
                    ManifestEntry(
                        source_id=SOURCE_ID, slice_key=pdf_slice, status="fail",
                        retrieved_at=now_iso(), url=pdf_url,
                        integrity_reason=pr.error or f"http_{pr.status}",
                    ), LAYER,
                )
                n_fail += 1
                continue
            ok, reason = pdf_integrity_ok(pr.content)
            if not ok:
                append_manifest(
                    ManifestEntry(
                        source_id=SOURCE_ID, slice_key=pdf_slice, status="fail",
                        retrieved_at=now_iso(), url=pdf_url, bytes=len(pr.content),
                        integrity_reason=reason,
                    ), LAYER,
                )
                n_fail += 1
                continue
            out = doc_dir / slug / pdf_name
            write_bytes(out, pr.content)
            append_manifest(
                ManifestEntry(
                    source_id=SOURCE_ID, slice_key=pdf_slice, status="ok",
                    retrieved_at=now_iso(), url=pdf_url,
                    bytes=len(pr.content), sha16=sha16(pr.content), md5=md5(pr.content),
                ), LAYER,
            )
            n_ok += 1

    append_bootstrap_log(SOURCE_ID, "ok",
                        actions=len(actions), pdf_ok=n_ok, pdf_fail=n_fail)
    if n_ok == 0 and not actions:
        write_decision(
            decision="skip",
            source_id=SOURCE_ID,
            skip_reason="source_unreachable_or_no_actions",
            skip_reason_detail="CFPB enforcement Wagtail API variants and paginated HTML index produced no actions in this run.",
            date=now_iso()[:10],
        )
    logger.info("[%s] done — actions=%d pdf_ok=%d pdf_fail=%d", SOURCE_ID, len(actions), n_ok, n_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
