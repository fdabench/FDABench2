from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    SCENARIO_ROOT, doc_raw_dir, fetch_with_retry, record_slice,
    log_decision, log_bootstrap, already_ok, sha16_file,
)

LAYER = "methodology"
SOURCE_ID = "power_sector_data_methodology"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "application/pdf;q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

DOCS: list[tuple[str, str, str]] = [
    ("epa_campd_data_elements",
     "https://campd.epa.gov/data/custom-data-download/data-elements",
     "html"),
    ("epa_part75_monitoring_methodology_landing",
     "https://www.epa.gov/airmarkets/part-75-monitoring-methodology",
     "html"),
    ("ferc_form1_instructions",
     "https://www.ferc.gov/sites/default/files/2020-04/form-1.pdf",
     "pdf"),
    ("pudl_data_dictionary_landing",
     "https://catalystcoop-pudl.readthedocs.io/en/latest/data_dictionaries/pudl_db.html",
     "html"),
    ("pudl_data_sources",
     "https://catalystcoop-pudl.readthedocs.io/en/latest/data_sources/index.html",
     "html"),
    ("noaa_nclimdiv_climate_divisions",
     "https://www.ncei.noaa.gov/access/monitoring/dyk/us-climate-divisions",
     "html"),
    ("noaa_nclimdiv_methodology_paper",
     "https://www.ncei.noaa.gov/monitoring-content/monitoring-references/maps/us-climate-divisions.pdf",
     "pdf"),
]

MIN_BYTES = {"html": 1000, "pdf": 5000}


def wayback_fallbacks(url: str) -> list[str]:
    prefixes = ["2024id_", "2023id_", "2022id_", "2024", "2023", "2022"]
    return [f"https://web.archive.org/web/{p}/{url}" for p in prefixes]


def per_source_manifest_path(raw_root: Path) -> Path:
    return raw_root / "_manifest.jsonl"


def append_per_source(raw_root: Path, row: dict) -> None:
    p = per_source_manifest_path(raw_root)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


def fetch_one(client: httpx.Client, url: str, dest: Path,
              kind: str) -> tuple[int, str, str]:
    resp = fetch_with_retry(client, "GET", url)
    resp.raise_for_status()
    n = len(resp.content)
    if n < MIN_BYTES.get(kind, 500):
        raise ValueError(f"size={n} below threshold for kind={kind}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    if kind == "pdf":
        with dest.open("rb") as fh:
            head = fh.read(5)
        if not head.startswith(b"%PDF"):
            dest.unlink(missing_ok=True)
            raise ValueError(f"non-pdf magic: {head!r}")
    return n, sha16_file(dest), str(resp.url)


def run() -> dict:
    raw_root = doc_raw_dir(LAYER, SOURCE_ID)
    n_ok = 0
    n_fail = 0
    unfetchable: list[str] = []

    with httpx.Client(headers=BROWSER_HEADERS, follow_redirects=True,
                      timeout=120) as client:
        for slug, url, kind in DOCS:
            slice_key = slug
            ext = ".pdf" if kind == "pdf" else ".html"
            dest = raw_root / f"{slug}{ext}"

            if already_ok(LAYER, SOURCE_ID, slice_key) and dest.exists() \
                    and dest.stat().st_size > 0:
                print(f"  [skip] {slug} (already ok)")
                n_ok += 1
                continue

            attempted: list[tuple[str, str]] = []
            success = False
            candidates = [url] + wayback_fallbacks(url)
            for candidate in candidates:
                try:
                    bytes_n, sha, final_url = fetch_one(client, candidate, dest, kind)
                    record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                                 url=candidate, final_url=final_url,
                                 bytes=bytes_n, sha16=sha, kind=kind)
                    append_per_source(raw_root, {
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "slug": slug,
                        "kind": kind,
                        "status": "ok",
                        "url": candidate,
                        "final_url": final_url,
                        "path": str(dest.relative_to(SCENARIO_ROOT)),
                        "bytes": bytes_n,
                        "sha16": sha,
                    })
                    print(f"  [ok]   {slug:48s} {bytes_n:>10,} bytes ({candidate})")
                    n_ok += 1
                    success = True
                    break
                except Exception as exc:
                    err = f"{type(exc).__name__}: {exc}"[:240]
                    attempted.append((candidate, err))
                    log_decision("bootstrap", SOURCE_ID, "fetch_retry",
                                 f"{slug}: {candidate} -> {err}")
                    continue

            if not success:
                n_fail += 1
                unfetchable.append(slug)
                last_err = attempted[-1][1] if attempted else "unknown"
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=url, kind=kind, error=last_err,
                             attempts=[a for a, _ in attempted])
                append_per_source(raw_root, {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "slug": slug,
                    "kind": kind,
                    "status": "fail",
                    "url": url,
                    "error": last_err,
                    "attempts": [a for a, _ in attempted],
                })
                log_decision("bootstrap", SOURCE_ID, "unfetchable",
                             f"{slug}: gave up after {len(attempted)} tries; last={last_err}")
                print(f"  [FAIL] {slug:48s} {last_err}")

    log_bootstrap(SOURCE_ID, "ok" if n_ok > 0 else "fail",
                  docs_ok=n_ok, docs_fail=n_fail,
                  unfetchable=unfetchable)
    return {"docs_ok": n_ok, "docs_fail": n_fail, "unfetchable": unfetchable}


run_sync = run


if __name__ == "__main__":
    summary = run()
    print(f"\nSummary: ok={summary['docs_ok']} fail={summary['docs_fail']}")
    if summary["unfetchable"]:
        print("Unfetchable slugs:", ", ".join(summary["unfetchable"]))
