from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import httpx

from . import _collect as C

CDX = "https://web.archive.org/cdx/search/cdx"


def _cdx(client: httpx.Client, url_prefix: str, year: int,
         filter_re: str | None = None,
         mimetype: str = "text/html") -> list[dict]:
    params = {
        "url": url_prefix,
        "matchType": "prefix",
        "output": "json",
        "limit": "5000",
        "from": str(year),
        "to": str(year),
        "filter": [
            "statuscode:200",
            f"mimetype:{mimetype}",
        ],
    }
    import time
    last_exc: Exception | None = None
    for attempt in range(4):
        try:
            if filter_re:
                from urllib.parse import urlencode
                flat = [
                    ("url", url_prefix),
                    ("matchType", "prefix"),
                    ("output", "json"),
                    ("limit", "5000"),
                    ("from", str(year)),
                    ("to", str(year)),
                    ("filter", "statuscode:200"),
                    ("filter", f"mimetype:{mimetype}"),
                    ("filter", filter_re),
                ]
                url = CDX + "?" + urlencode(flat)
                r = client.get(url, timeout=240, headers=C.BROWSER_HEADERS)
            else:
                r = client.get(CDX, params=params, timeout=240, headers=C.BROWSER_HEADERS)
            if r.status_code in (429, 503, 504, 520, 522):
                time.sleep(min(2 ** attempt + 5, 60))
                last_exc = httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
                continue
            r.raise_for_status()
            break
        except httpx.RequestError as exc:
            last_exc = exc
            time.sleep(min(2 ** attempt + 5, 60))
    else:
        if last_exc:
            raise last_exc
    rows = r.json()
    if not rows:
        return []
    header = rows[0]
    return [dict(zip(header, row)) for row in rows[1:]]


def capture_year(
    *,
    client: httpx.Client,
    layer: str,
    source_id: str,
    url_prefix: str,
    year: int,
    detail_path_re: str,
    max_docs: int,
    filter_re: str | None = None,
    file_ext: str = ".html",
    mimetype: str = "text/html",
    content_year_re: str | None = None,
    cdx_year_window: tuple[int, int] | None = None,
) -> dict:
    raw_root = C.doc_raw_dir(layer, source_id) / "raw" / str(year)
    raw_root.mkdir(parents=True, exist_ok=True)
    per_doc_manifest = C.doc_raw_dir(layer, source_id) / "_manifest.jsonl"

    cdx_window = cdx_year_window or (year, year)
    rows = _cdx(client, url_prefix, cdx_window[0], filter_re=filter_re, mimetype=mimetype) if cdx_window[0] == cdx_window[1] else []
    if cdx_window[0] != cdx_window[1]:
        for cy in range(cdx_window[0], cdx_window[1] + 1):
            rows.extend(_cdx(client, url_prefix, cy, filter_re=filter_re, mimetype=mimetype))
    detail_re = re.compile(detail_path_re, re.IGNORECASE)
    cy_re = re.compile(content_year_re, re.IGNORECASE) if content_year_re else None

    by_key: dict[str, dict] = {}
    for r in rows:
        urlkey = r.get("urlkey", "")
        orig = r.get("original", "")
        if not detail_re.search(orig):
            continue
        if cy_re and not cy_re.search(orig):
            continue
        prev = by_key.get(urlkey)
        if prev is None or r.get("timestamp", "") < prev.get("timestamp", ""):
            by_key[urlkey] = r

    picks = list(by_key.values())[:max_docs]

    ok = 0
    fail = 0
    written_paths: list[str] = []
    for r in picks:
        ts = r["timestamp"]
        orig = r["original"]
        wb_url = f"https://web.archive.org/web/{ts}id_/{orig}"
        digest = hashlib.sha1(orig.encode("utf-8")).hexdigest()[:16]
        dest = raw_root / f"{digest}{file_ext}"
        if dest.exists() and dest.stat().st_size > 1024:
            ok += 1
            written_paths.append(str(dest.relative_to(C.SCENARIO_ROOT)))
            continue
        try:
            n = C.stream_to_file(client, wb_url, dest)
        except Exception as exc:
            fail += 1
            C.log_decision("bootstrap", source_id, "doc_skip", f"{year}/{orig}: {exc}")
            continue

        kind = "html" if file_ext == ".html" else ("pdf" if file_ext == ".pdf" else "generic")
        ok_int, reason = C.integrity_check(dest, kind)
        if not ok_int:
            try:
                dest.unlink()
            except OSError:
                pass
            fail += 1
            C.log_decision("bootstrap", source_id, "doc_skip", f"{year}/{orig}: integrity={reason}")
            continue

        with per_doc_manifest.open("a") as fh:
            fh.write(json.dumps({
                "year": year,
                "source_url": orig,
                "wayback_url": wb_url,
                "wayback_timestamp": ts,
                "path": str(dest.relative_to(C.SCENARIO_ROOT)),
                "bytes": n,
                "sha16": C.sha16_file(dest),
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }) + "\n")
        ok += 1
        written_paths.append(str(dest.relative_to(C.SCENARIO_ROOT)))

    return {
        "cdx_rows": len(rows),
        "detail_matches": len(by_key),
        "fetched_ok": ok,
        "fetched_fail": fail,
        "max_docs": max_docs,
    }
