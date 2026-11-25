from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

TARGETS = [
    ("regulation", "dot_atcr_monthly"),
    ("events", "faa_news_aviation"),
    ("events", "ntsb_news_aviation"),
    ("enforcement", "dot_aviation_orders"),
]

PDF_HREF_RE = re.compile(rb'href=["\']([^"\']+\.pdf[^"\']*)["\']', re.IGNORECASE)
SAME_DOMAIN_HOSTS = (
    "transportation.gov", "www.transportation.gov",
    "faa.gov", "www.faa.gov",
    "ntsb.gov", "www.ntsb.gov",
    "dot.gov", "www.dot.gov",
)
MAX_LINKED_PDFS_PER_HTML = 5
TOTAL_PDF_CAP = 600


def _absolutize(href: str, base: str) -> str | None:
    href = href.strip()
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("http://") or href.startswith("https://"):
        return href
    if href.startswith("/"):
        try:
            p = urllib.parse.urlparse(base)
            return f"{p.scheme}://{p.netloc}{href}"
        except Exception:
            return None
    return None


def _is_same_domain(url: str) -> bool:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
    except Exception:
        return False
    return host in SAME_DOMAIN_HOSTS


def _wayback_fetch(client: httpx.Client, url: str, dest: Path) -> tuple[str | None, int]:
    try:
        n = C.stream_to_file(client, url, dest)
        return (None, n)
    except (httpx.HTTPError, OSError):
        pass
    wb = C.fetch_via_wayback(client, dest=dest, target_date=None, url=url) if False else None
    try:
        wb = C.fetch_via_wayback(client, url, dest)
    except Exception:
        wb = None
    if wb:
        return (wb, dest.stat().st_size if dest.exists() else 0)
    return (None, 0)


def _load_per_doc_manifest(layer: str, source_id: str) -> list[dict]:
    p = C.doc_raw_dir(layer, source_id) / "_manifest.jsonl"
    if not p.exists():
        return []
    out: list[dict] = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _existing_linked_pdf_keys(per_doc: list[dict]) -> set[str]:
    keys = set()
    for r in per_doc:
        if r.get("kind") == "linked_pdf":
            keys.add(r.get("source_url", ""))
    return keys


def _walk_html_dir(layer: str, source_id: str) -> list[Path]:
    base = C.doc_raw_dir(layer, source_id) / "raw"
    if not base.exists():
        return []
    return sorted(base.rglob("*.html"))


def _scrape_pdfs(html_path: Path, page_url: str) -> list[str]:
    try:
        data = html_path.read_bytes()
    except OSError:
        return []
    out: list[str] = []
    for m in PDF_HREF_RE.finditer(data):
        href = m.group(1).decode("utf-8", errors="replace")
        href = href.replace("&amp;", "&")
        absurl = _absolutize(href, page_url)
        if not absurl or not _is_same_domain(absurl):
            continue
        try:
            p = urllib.parse.urlparse(absurl)
            cleaned = urllib.parse.urlunparse((p.scheme, p.netloc, p.path, "", "", ""))
        except Exception:
            cleaned = absurl
        if cleaned not in out:
            out.append(cleaned)
        if len(out) >= MAX_LINKED_PDFS_PER_HTML:
            break
    return out


def main() -> dict:
    grand_total_fetched = 0
    grand_total_skipped = 0
    grand_total_failed = 0
    per_source_counts: dict[str, dict] = {}

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for layer, source_id in TARGETS:
            per_doc = _load_per_doc_manifest(layer, source_id)
            existing = _existing_linked_pdf_keys(per_doc)

            html_url_map: dict[str, str] = {}
            for r in per_doc:
                p = r.get("path", "")
                if p.endswith(".html"):
                    html_url_map[p] = r.get("source_url", "")

            html_paths = _walk_html_dir(layer, source_id)
            fetched = 0
            skipped = 0
            failed = 0

            for html_path in html_paths:
                if grand_total_fetched >= TOTAL_PDF_CAP:
                    break
                rel = str(html_path.relative_to(C.SCENARIO_ROOT))
                page_url = html_url_map.get(rel, "")
                if not page_url:
                    continue
                pdf_urls = _scrape_pdfs(html_path, page_url)
                if not pdf_urls:
                    continue

                pdf_dir = html_path.parent / "linked_pdfs" / html_path.stem
                pdf_dir.mkdir(parents=True, exist_ok=True)

                for pdf_url in pdf_urls:
                    if grand_total_fetched >= TOTAL_PDF_CAP:
                        break
                    if pdf_url in existing:
                        skipped += 1
                        continue
                    digest = hashlib.sha1(pdf_url.encode("utf-8")).hexdigest()[:16]
                    pdf_dest = pdf_dir / f"{digest}.pdf"
                    if pdf_dest.exists() and pdf_dest.stat().st_size > 1024:
                        existing.add(pdf_url)
                        skipped += 1
                        continue

                    wb_url, n = _wayback_fetch(client, pdf_url, pdf_dest)
                    if n == 0:
                        failed += 1
                        C.log_decision("bootstrap", source_id, "linked_pdf_skip",
                                       f"{pdf_url}: no fetch")
                        continue
                    ok, reason = C.integrity_check(pdf_dest, "pdf")
                    if not ok:
                        try:
                            pdf_dest.unlink()
                        except OSError:
                            pass
                        failed += 1
                        C.log_decision("bootstrap", source_id, "linked_pdf_skip",
                                       f"{pdf_url}: integrity={reason}")
                        continue

                    row = {
                        "kind": "linked_pdf",
                        "source_url": pdf_url,
                        "wayback_url": wb_url,
                        "parent_html": rel,
                        "path": str(pdf_dest.relative_to(C.SCENARIO_ROOT)),
                        "bytes": n,
                        "sha16": C.sha16_file(pdf_dest),
                        "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    }
                    with (C.doc_raw_dir(layer, source_id) / "_manifest.jsonl").open("a") as fh:
                        fh.write(json.dumps(row) + "\n")
                    existing.add(pdf_url)
                    fetched += 1
                    grand_total_fetched += 1

            per_source_counts[source_id] = {
                "html_pages_walked": len(html_paths),
                "linked_pdfs_fetched": fetched,
                "linked_pdfs_skipped": skipped,
                "linked_pdfs_failed": failed,
            }
            grand_total_skipped += skipped
            grand_total_failed += failed

    summary = {
        "kind": "doc_pdf_followup",
        "fetched": grand_total_fetched,
        "skipped": grand_total_skipped,
        "failed": grand_total_failed,
        "per_source": per_source_counts,
    }
    C.log_bootstrap("doc_pdf_followup", "done", **summary)
    return summary


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
