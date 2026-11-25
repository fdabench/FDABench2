from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    log_bootstrap,
    record_slice,
    sha16,
    write_bytes_atomic,
)

LAYER = "regulation"


EU_REGULATION_URLS = [
    "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32013R0543",
    "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32018R0732",
    "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:02013R0543-20180503",
    "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32013R0543",
    "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32018R0732",
]

ACER_REPORT_URLS = [
    "https://www.acer.europa.eu/electricity/market-monitoring-report",
    "https://www.acer.europa.eu/publications",
]

NATIONAL_REGULATOR_URLS = {
    "CRE":    [
        "https://www.cre.fr/",
        "https://www.cre.fr/marches.html",
    ],
    "BNETZA": [
        "https://www.bundesnetzagentur.de/EN/Home/home_node.html",
        "https://www.smard.de/en",
    ],
    "OFGEM":  [
        "https://www.ofgem.gov.uk/energy-data-and-research/data-portal/all-available-charts",
        "https://www.ofgem.gov.uk/publications",
    ],
    "CNMC":   [
        "https://www.cnmc.es/en",
    ],
}


def _docs_dir(category: str) -> Path:
    p = SCENARIO_ROOT / "output" / "documents" / LAYER / category
    p.mkdir(parents=True, exist_ok=True)
    return p


def _fetch_one(client: httpx.Client, source_id: str, category: str, url: str) -> bool:
    slice_key = hashlib.sha1(url.encode()).hexdigest()[:12]
    if already_ok(LAYER, source_id, slice_key):
        return False
    try:
        resp = fetch_with_retry(client, "GET", url, headers={
            "User-Agent": "Mozilla/5.0 archive-eu_electricity_market/1.0",
            "Accept": "text/html,application/pdf,*/*",
        })
    except Exception as exc:
        record_slice(LAYER, source_id, slice_key, "fail", url=url, error=str(exc))
        return False
    if resp.status_code != 200:
        record_slice(LAYER, source_id, slice_key, "fail",
                     url=url, http=resp.status_code)
        return False

    ctype = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    ext = ".pdf" if "pdf" in ctype else ".html"
    docs_dir = _docs_dir(category)
    raw_path = docs_dir / f"{slice_key}{ext}"
    write_bytes_atomic(raw_path, resp.content)
    record_slice(
        LAYER, source_id, slice_key, "ok",
        url=url, bytes=len(resp.content),
        sha16=sha16(resp.content),
        content_type=ctype,
    )
    sidecar = raw_path.with_suffix(raw_path.suffix + ".meta.json")
    sidecar.write_text(json.dumps({
        "source_id": source_id,
        "category": category,
        "url": url,
        "content_type": ctype,
        "bytes": len(resp.content),
        "sha16": sha16(resp.content),
    }, indent=2))
    return True


def run() -> int:
    n_ok = 0
    with httpx.Client(follow_redirects=True, timeout=60) as client:
        for url in EU_REGULATION_URLS:
            if _fetch_one(client, "eu_regulation_543_2013", "eu_regulation_543_2013", url):
                n_ok += 1
        for url in ACER_REPORT_URLS:
            if _fetch_one(client, "acer_market_monitoring", "acer", url):
                n_ok += 1
        for reg, urls in NATIONAL_REGULATOR_URLS.items():
            for url in urls:
                if _fetch_one(client, "national_regulators", f"national/{reg.lower()}", url):
                    n_ok += 1
    log_bootstrap("documents", "completed", artifacts=n_ok)
    return n_ok


def main() -> None:
    n = run()
    print(f"documents: {n} artifacts archived")


if __name__ == "__main__":
    main()
