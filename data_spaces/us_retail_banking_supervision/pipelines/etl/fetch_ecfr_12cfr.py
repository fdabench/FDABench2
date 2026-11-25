from __future__ import annotations

import json
from datetime import date

from ._common import (
    DATASETS_ROOT, DOCUMENTS_ROOT, ManifestEntry,
    append_bootstrap_log, append_manifest, http_get, logger,
    md5, now_iso, sha16, write_bytes, write_text, already_done,
)

SOURCE_ID = "ecfr_12cfr_consumer"
LAYER = "regulation"
API_BASE = "https://www.ecfr.gov/api/versioner/v1"

PARTS_TITLE_12 = ["1002", "1005", "1006", "1016", "1022", "1026", "1030", "1090"]
PARTS_OTHER_TITLES = [("12", "229")]

WINDOW_START = date(2018, 1, 1)
WINDOW_END = date(2026, 4, 30)


def _fetch_versions_title(title: str) -> list[dict]:
    url = f"{API_BASE}/versions/title-{title}.json"
    r = http_get(url, timeout=120.0)
    if r.error or r.status != 200:
        logger.error("[%s] versions list fetch failed for title-%s: %s", SOURCE_ID, title, r.error)
        return []
    try:
        data = json.loads(r.content)
        return data.get("content_versions", [])
    except Exception as e:
        logger.error("[%s] parse error for title-%s: %s", SOURCE_ID, title, e)
        return []


def _fetch_part_at_date(title: str, part: str, eff_date: str) -> bytes | None:
    url = f"{API_BASE}/full/{eff_date}/title-{title}.xml"
    params = f"?part={part}"
    r = http_get(url + params, timeout=120.0)
    if r.error or r.status != 200:
        logger.warning("[%s] fetch failed title=%s part=%s date=%s: %s", SOURCE_ID, title, part, eff_date, r.error)
        return None
    return r.content


def run() -> int:
    raw_dir = DATASETS_ROOT / LAYER / "ecfr_12cfr"
    doc_dir = DOCUMENTS_ROOT / LAYER / "ecfr_12cfr"
    raw_dir.mkdir(parents=True, exist_ok=True)
    doc_dir.mkdir(parents=True, exist_ok=True)

    n_ok = 0
    n_fail = 0

    versions = _fetch_versions_title("12")
    if not versions:
        append_bootstrap_log(SOURCE_ID, "fail", reason="title_12_versions_unavailable")
        return 1

    parts_dates: dict[str, set[str]] = {}
    for v in versions:
        eff = v.get("amendment_date") or v.get("date")
        ident = v.get("identifier", "")
        if not eff:
            continue
        try:
            d = date.fromisoformat(eff)
        except Exception:
            continue
        if d < WINDOW_START or d > WINDOW_END:
            continue
        part = ident.split(".")[0] if ident else None
        if not part or part not in PARTS_TITLE_12:
            continue
        parts_dates.setdefault(part, set()).add(eff)

    for part, dates in parts_dates.items():
        for eff in sorted(dates):
            slice_key = f"title=12_part={part}_eff={eff}"
            if already_done(LAYER, SOURCE_ID, slice_key):
                continue
            xml_bytes = _fetch_part_at_date("12", part, eff)
            if not xml_bytes:
                append_manifest(
                    ManifestEntry(
                        source_id=SOURCE_ID, slice_key=slice_key, status="fail",
                        retrieved_at=now_iso(), url=f"{API_BASE}/full/{eff}/title-12.xml?part={part}",
                    ), LAYER,
                )
                n_fail += 1
                continue
            out = raw_dir / f"title-12_part-{part}_eff-{eff}.xml"
            write_bytes(out, xml_bytes)
            append_manifest(
                ManifestEntry(
                    source_id=SOURCE_ID, slice_key=slice_key, status="ok",
                    retrieved_at=now_iso(),
                    url=f"{API_BASE}/full/{eff}/title-12.xml?part={part}",
                    bytes=len(xml_bytes), sha16=sha16(xml_bytes), md5=md5(xml_bytes),
                ), LAYER,
            )
            n_ok += 1

    for title, part in PARTS_OTHER_TITLES:
        pass

    append_bootstrap_log(SOURCE_ID, "ok" if n_ok > 0 else "partial",
                        ok_count=n_ok, fail_count=n_fail)
    logger.info("[%s] done — ok=%d fail=%d", SOURCE_ID, n_ok, n_fail)
    return 0 if n_ok > 0 else 1


if __name__ == "__main__":
    raise SystemExit(run())
