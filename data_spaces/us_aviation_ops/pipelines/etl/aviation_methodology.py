from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from . import _collect as C

LAYER = "methodology"
SOURCE_ID = "aviation_data_methodology"

DOCS: list[tuple[str, str, str]] = [
    ("bts_ontime_fields",
     "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGJ",
     "html"),
    ("bts_ontime_table_info",
     "https://www.transtats.bts.gov/TableInfo.asp?gnoyr_VQ=FGJ",
     "html"),
    ("bts_ontime_database_info",
     "https://www.transtats.bts.gov/DatabaseInfo.asp?DB_ID=120",
     "html"),
    ("bts_t100_segment_fields",
     "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FIM",
     "html"),
    ("bts_carrier_decode_fields",
     "https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FIL",
     "html"),
    ("noaa_lcd_documentation",
     "https://www.ncei.noaa.gov/data/local-climatological-data/doc/LCD_documentation.pdf",
     "pdf"),
    ("faa_aircraft_registry_readme",
     "https://www.faa.gov/sites/faa.gov/files/data_research/aviation_data_statistics/civil_aviation_registry/ARDataReadme.pdf",
     "pdf"),
    ("faa_nasr_subscriber_layouts",
     "https://nfdc.faa.gov/webContent/56DaySub/CurrentSub.zip",
     "zip"),
]

MIN_BYTES = {"html": 4 * 1024, "pdf": 50 * 1024, "zip": 4 * 1024}


def _doc_root() -> Path:
    p = C.DOCUMENTS / LAYER / SOURCE_ID / "raw"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _per_source_manifest() -> Path:
    return C.DOCUMENTS / LAYER / SOURCE_ID / "_manifest.jsonl"


def _append_manifest(row: dict) -> None:
    path = _per_source_manifest()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def _try_direct(client: httpx.Client, url: str, dest: Path, kind: str) -> tuple[bool, str, int]:
    try:
        resp = C.fetch_with_retry(client, "GET", url, follow_redirects=True, headers=C.BROWSER_HEADERS)
    except Exception as exc:
        return False, f"request_error: {exc}", 0
    if resp.status_code != 200:
        return False, f"http_{resp.status_code}", 0
    body = resp.content
    if len(body) < MIN_BYTES.get(kind, 1024):
        return False, f"undersized_{len(body)}", len(body)
    dest.write_bytes(body)
    ok, reason = C.integrity_check(dest, kind)
    if not ok:
        try:
            dest.unlink()
        except OSError:
            pass
        return False, f"integrity_{reason}", 0
    return True, "ok", dest.stat().st_size


def _try_wayback(client: httpx.Client, url: str, dest: Path, kind: str) -> tuple[bool, str, int, str | None]:
    wb_url = C.wayback_lookup(client, url)
    if not wb_url:
        return False, "wayback_no_snapshot", 0, None
    try:
        n = C.stream_to_file(client, wb_url, dest)
    except Exception as exc:
        return False, f"wayback_request_error: {exc}", 0, wb_url
    if n < MIN_BYTES.get(kind, 1024):
        try:
            dest.unlink()
        except OSError:
            pass
        return False, f"wayback_undersized_{n}", 0, wb_url
    ok, reason = C.integrity_check(dest, kind)
    if not ok:
        try:
            dest.unlink()
        except OSError:
            pass
        return False, f"wayback_integrity_{reason}", 0, wb_url
    return True, "ok", dest.stat().st_size, wb_url


def main() -> dict:
    raw_root = _doc_root()
    n_ok = 0
    n_fail = 0
    n_wayback = 0
    total_bytes = 0
    per_url: list[dict] = []

    with httpx.Client(headers=C.BROWSER_HEADERS, follow_redirects=True) as client:
        for slug, url, kind in DOCS:
            ext = {"html": "html", "pdf": "pdf", "zip": "zip"}[kind]
            dest = raw_root / f"{slug}.{ext}"

            if dest.exists() and dest.stat().st_size >= MIN_BYTES.get(kind, 1024):
                ok_int, _ = C.integrity_check(dest, kind)
                if ok_int:
                    size = dest.stat().st_size
                    total_bytes += size
                    n_ok += 1
                    per_url.append({"slug": slug, "outcome": "already_ok", "bytes": size, "url": url})
                    continue

            ok, reason, n = _try_direct(client, url, dest, kind)
            wb_url: str | None = None
            outcome = "ok"
            direct_reason = None

            if not ok:
                direct_reason = reason
                C.log_decision("bootstrap", SOURCE_ID, "direct_fail", f"{slug}: {reason}; trying wayback")
                ok, wb_reason, n, wb_url = _try_wayback(client, url, dest, kind)
                if ok:
                    outcome = "wayback"
                    n_wayback += 1
                    reason = "ok"
                else:
                    reason = f"unfetchable (direct={direct_reason}; wayback={wb_reason})"

            row = {
                "source_id": SOURCE_ID,
                "slug": slug,
                "kind": kind,
                "source_url": url,
                "wayback_url": wb_url,
                "status": "ok" if ok else "fail",
                "outcome": outcome if ok else "fail",
                "reason": reason,
                "bytes": n,
                "path": str(dest.relative_to(C.SCENARIO_ROOT)) if ok else None,
                "sha16": C.sha16_file(dest) if ok and dest.exists() else None,
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
            _append_manifest(row)

            if ok:
                n_ok += 1
                total_bytes += n
                per_url.append({"slug": slug, "outcome": outcome, "bytes": n,
                                "url": url, "wayback_url": wb_url})
            else:
                n_fail += 1
                per_url.append({"slug": slug, "outcome": "fail", "reason": reason,
                                "url": url, "wayback_url": wb_url})
                C.log_decision("bootstrap", SOURCE_ID, "fetch_fail", f"{slug}: {reason}")

    slice_status = "ok" if n_ok > 0 and n_fail == 0 else ("partial" if n_ok > 0 else "fail")
    C.record_slice(LAYER, SOURCE_ID, "all", slice_status,
                   docs_total=len(DOCS), docs_ok=n_ok, docs_fail=n_fail,
                   docs_via_wayback=n_wayback, total_bytes=total_bytes)

    summary = {
        "kind": SOURCE_ID,
        "docs_total": len(DOCS),
        "docs_ok": n_ok,
        "docs_fail": n_fail,
        "docs_via_wayback": n_wayback,
        "total_bytes": total_bytes,
        "per_url": per_url,
    }
    C.log_bootstrap(SOURCE_ID, slice_status, **{k: v for k, v in summary.items() if k != "per_url"})
    if n_ok > 0:
        C.set_last_extracted(SOURCE_ID)
    return summary


if __name__ == "__main__":
    out = main()
    print(json.dumps(out, indent=2, default=str))
