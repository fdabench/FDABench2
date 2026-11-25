from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    log_bootstrap,
    log_decision,
    record_slice,
    sha16,
    write_bytes_atomic,
)

LAYER = "methodology"
SOURCE_ID = "eu_data_methodology"

DOCS: list[tuple[str, str, str]] = [
    ("entsoe_transparency_extraction_guide",
     "https://eepublicdownloads.entsoe.eu/clean-documents/EDI/Library/cim_based/schema/Transparency_Platform_Data_Extraction_Guide_v6_r9.pdf",
     "pdf"),
    ("entsoe_detailed_data_view_manual",
     "https://transparency.entsoe.eu/content/static_content/Static%20content/knowledge%20base/data-views/Detailed%20Data%20View%20Manual.pdf",
     "pdf"),
    ("energycharts_openapi_spec",
     "https://api.energy-charts.info/openapi.json",
     "json"),
    ("energycharts_help",
     "https://www.energy-charts.info/charts/power/help_l_en.htm",
     "html"),
    ("era5_documentation_landing",
     "https://confluence.ecmwf.int/display/CKB/ERA5%3A+data+documentation",
     "html"),
    ("openmeteo_historical_api_doc",
     "https://open-meteo.com/en/docs/historical-weather-api",
     "html"),
    ("eurostat_nrg_bal_esms",
     "https://ec.europa.eu/eurostat/cache/metadata/en/nrg_bal_esms.htm",
     "html"),
    ("eurostat_energy_balance_guide",
     "https://ec.europa.eu/eurostat/documents/38154/4956218/Energy-Balance-Guide-2019-Edition.pdf",
     "pdf"),
]

EUROSTAT_GUIDE_FALLBACKS: list[str] = [
    "https://ec.europa.eu/eurostat/documents/38154/4956218/ENERGY-BALANCE-GUIDE-DRAFT-31JANUARY2019.pdf",
    "https://ec.europa.eu/eurostat/documents/38154/16135593/Energy-balance-guide.pdf",
]

MIN_BYTES = {"html": 10_000, "pdf": 50_000, "json": 2_000}


def _raw_dir() -> Path:
    p = SCENARIO_ROOT / "output" / "documents" / LAYER / SOURCE_ID / "raw"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _manifest_path() -> Path:
    return _raw_dir() / "_manifest.jsonl"


def _append_manifest(row: dict) -> None:
    with _manifest_path().open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def _wayback_url(url: str) -> str:
    return f"https://web.archive.org/web/2024id_/{url}"


def _try_fetch(client: httpx.Client, url: str) -> tuple[httpx.Response | None, str | None]:
    try:
        resp = fetch_with_retry(client, "GET", url, headers={
            "User-Agent": "Mozilla/5.0 archive-eu_electricity_market/1.0 (methodology archive)",
            "Accept": "text/html,application/pdf,application/json,*/*",
        })
    except Exception as exc:
        return None, str(exc)
    return resp, None


def _ok_size(kind: str, n_bytes: int) -> bool:
    return n_bytes >= MIN_BYTES.get(kind, 0)


def _fetch_one(client: httpx.Client, slug: str, url: str, kind: str,
               extra_fallbacks: list[str] | None = None) -> dict:
    raw = _raw_dir()
    dest = raw / f"{slug}.{kind}"
    candidates: list[tuple[str, str]] = [("primary", url)]
    candidates.append(("wayback", _wayback_url(url)))
    if extra_fallbacks:
        for i, u in enumerate(extra_fallbacks):
            candidates.append((f"fallback_{i+1}", u))

    attempts: list[dict] = []
    for label, candidate_url in candidates:
        resp, err = _try_fetch(client, candidate_url)
        if resp is None:
            attempts.append({"via": label, "url": candidate_url, "error": err})
            continue
        n = len(resp.content)
        attempts.append({
            "via": label, "url": candidate_url,
            "http": resp.status_code, "bytes": n,
            "content_type": resp.headers.get("content-type", ""),
        })
        if resp.status_code != 200:
            continue
        if not _ok_size(kind, n):
            continue
        write_bytes_atomic(dest, resp.content)
        row = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "source_id": SOURCE_ID,
            "slug": slug,
            "kind": kind,
            "via": label,
            "url": candidate_url,
            "primary_url": url,
            "path": str(dest.relative_to(SCENARIO_ROOT)),
            "bytes": n,
            "sha16": sha16(resp.content),
            "content_type": resp.headers.get("content-type", ""),
            "status": "ok",
            "attempts": attempts,
        }
        _append_manifest(row)
        record_slice(LAYER, SOURCE_ID, slug, "ok",
                     doc=True, via=label, url=candidate_url,
                     bytes=n, sha16=row["sha16"])
        return row

    row = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "source_id": SOURCE_ID,
        "slug": slug,
        "kind": kind,
        "url": url,
        "status": "unfetchable",
        "attempts": attempts,
    }
    _append_manifest(row)
    record_slice(LAYER, SOURCE_ID, slug, "unfetchable",
                 doc=True, url=url, attempts=attempts)
    log_decision("bootstrap", SOURCE_ID, "unfetchable",
                 f"{slug}: all candidates failed",
                 attempts=attempts)
    return row


def run() -> dict:
    n_ok = n_fail = 0
    rows: list[dict] = []
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for slug, url, kind in DOCS:
            extra = EUROSTAT_GUIDE_FALLBACKS if slug == "eurostat_energy_balance_guide" else None
            row = _fetch_one(client, slug, url, kind, extra_fallbacks=extra)
            rows.append(row)
            if row["status"] == "ok":
                n_ok += 1
            else:
                n_fail += 1

    total_bytes = sum(r.get("bytes", 0) for r in rows if r["status"] == "ok")
    log_bootstrap(SOURCE_ID, "completed",
                  docs_ok=n_ok, docs_fail=n_fail,
                  total_bytes=total_bytes)
    summary = {
        "source_id": SOURCE_ID,
        "docs_ok": n_ok,
        "docs_fail": n_fail,
        "total_bytes": total_bytes,
        "rows": rows,
    }
    return summary


def main() -> None:
    s = run()
    print(json.dumps({k: v for k, v in s.items() if k != "rows"}, indent=2))
    for r in s["rows"]:
        marker = "OK   " if r["status"] == "ok" else "FAIL "
        via = r.get("via", "-")
        nb = r.get("bytes", 0)
        print(f"  {marker} {r['slug']:42s} via={via:9s} bytes={nb}")


if __name__ == "__main__":
    main()
