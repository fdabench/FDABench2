from __future__ import annotations

import json
import urllib.parse
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get,
    logger, md5, now_iso, pdf_integrity_ok, sha16,
    write_bytes, write_text, already_done,
)

SOURCE_ID = "cfpb_rules_fr"
LAYER = "regulation"
API_URL = "https://www.federalregister.gov/api/v1/documents.json"

WINDOW_START = "2018-01-01"
WINDOW_END = "2026-04-30"


def _page(after: str | None) -> dict | None:
    params = {
        "conditions[agencies][]": "consumer-financial-protection-bureau",
        "conditions[publication_date][gte]": WINDOW_START,
        "conditions[publication_date][lte]": WINDOW_END,
        "fields[]": [
            "document_number", "title", "type", "abstract",
            "publication_date", "effective_on", "agency_names",
            "cfr_references", "pdf_url", "html_url", "json_url",
        ],
        "per_page": 1000,
        "order": "oldest",
    }
    if after:
        params["conditions[publication_date][gt]"] = after
        del params["conditions[publication_date][gte]"]
    qs = urllib.parse.urlencode(params, doseq=True)
    url = f"{API_URL}?{qs}"
    r = http_get(url, timeout=60.0)
    if r.error or r.status != 200:
        logger.warning("[%s] page fetch failed after=%s: %s", SOURCE_ID, after, r.error)
        return None
    try:
        return json.loads(r.content)
    except Exception:
        return None


def run() -> int:
    index_dir = DATASETS_ROOT / LAYER / "cfpb_rules_fr"
    doc_dir = DOCUMENTS_ROOT / LAYER / "cfpb_rules_fr"
    index_dir.mkdir(parents=True, exist_ok=True)
    doc_dir.mkdir(parents=True, exist_ok=True)
    index_path = index_dir / "index.jsonl"

    seen_after: str | None = None
    rows: list[dict] = []
    while True:
        page = _page(seen_after)
        if not page or not page.get("results"):
            break
        for doc in page["results"]:
            rows.append(doc)
        last = page["results"][-1]
        new_after = last.get("publication_date")
        if new_after == seen_after:
            break
        seen_after = new_after
        if page.get("next_page_url") is None:
            break

    with index_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    logger.info("[%s] index built — %d notices", SOURCE_ID, len(rows))

    n_pdf_ok = 0
    n_pdf_fail = 0
    for row in rows:
        docnum = row.get("document_number")
        pdf_url = row.get("pdf_url")
        if not docnum or not pdf_url:
            continue
        slice_key = f"docnum={docnum}"
        if already_done(LAYER, SOURCE_ID, slice_key):
            continue
        r = http_get(pdf_url, timeout=120.0)
        if r.error or r.status != 200:
            append_manifest(
                ManifestEntry(
                    source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                    retrieved_at=now_iso(), url=pdf_url,
                    integrity_reason=r.error or f"http_{r.status}",
                ), LAYER,
            )
            n_pdf_fail += 1
            continue
        ok, reason = pdf_integrity_ok(r.content)
        if not ok:
            append_manifest(
                ManifestEntry(
                    source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                    retrieved_at=now_iso(), url=pdf_url, bytes=len(r.content),
                    integrity_reason=reason,
                ), LAYER,
            )
            n_pdf_fail += 1
            continue
        out = doc_dir / f"{docnum}.pdf"
        write_bytes(out, r.content)
        meta_out = doc_dir / f"{docnum}.json"
        write_text(meta_out, json.dumps(row, indent=2, ensure_ascii=False))
        append_manifest(
            ManifestEntry(
                source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                retrieved_at=now_iso(), url=pdf_url,
                bytes=len(r.content), sha16=sha16(r.content), md5=md5(r.content),
                extra={"effective_on": row.get("effective_on"), "type": row.get("type")},
            ), LAYER,
        )
        n_pdf_ok += 1

    append_bootstrap_log(
        SOURCE_ID, "ok",
        index_count=len(rows), pdf_ok=n_pdf_ok, pdf_fail=n_pdf_fail,
    )
    logger.info("[%s] done — index=%d pdf_ok=%d pdf_fail=%d", SOURCE_ID, len(rows), n_pdf_ok, n_pdf_fail)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
