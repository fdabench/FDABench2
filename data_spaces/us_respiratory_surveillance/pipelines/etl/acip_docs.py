from __future__ import annotations

import time
from urllib.parse import urlparse

import httpx

from ._collect import (
    SCENARIO_ROOT,
    fetch_with_retry,
    integrity_html,
    integrity_pdf,
    log_decision,
    record_doc_slice,
    sha16,
    write_last_extracted,
    doc_manifest_path,
    already_ok,
)

LAYER = "public_health_communication"
SOURCE = "cdc_acip_recommendations"

ACIP_DOCS: list[tuple[str, str, str]] = [
    ("acip_flu_2023_24",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/72/rr/pdfs/rr7202a1-H.pdf"),
    ("acip_flu_2024_25",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/73/rr/pdfs/rr7305a1-H.pdf"),
    ("acip_flu_2025_26",
     "html",
     "https://www.cdc.gov/mmwr/volumes/74/rr/rr7402a1.htm"),
    ("acip_recommendations_landing",
     "html",
     "https://www.cdc.gov/acip/about/index.html"),
    ("acip_respiratory_viruses_landing",
     "html",
     "https://www.cdc.gov/respiratory-viruses/index.html"),
    ("acip_rsv_adults_2023",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/72/wr/pdfs/mm7229a4-H.pdf"),
    ("acip_rsv_infants_nirsevimab_2023",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/72/wr/pdfs/mm7234a4-H.pdf"),
    ("acip_rsv_maternal_2023",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/72/wr/pdfs/mm7241e1-H.pdf"),
    ("acip_rsv_adults_updated_2024",
     "pdf",
     "https://www.cdc.gov/mmwr/volumes/73/wr/pdfs/mm7332e1-H.pdf"),
    ("mmwr_volumes_index",
     "html",
     "https://www.cdc.gov/mmwr/volumes/74/wr/index.html"),
]


def run() -> None:
    docs_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / SOURCE
    raw_dir = docs_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    manifest = doc_manifest_path(LAYER, SOURCE)
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    with httpx.Client(headers=headers, timeout=60, follow_redirects=True) as client:
        for slice_key, kind, url in ACIP_DOCS:
            if already_ok(manifest, SOURCE, slice_key):
                continue
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200:
                    record_doc_slice(LAYER, SOURCE, slice_key, "fail",
                                     reason=f"http_{resp.status_code}", url=url)
                    log_decision("bootstrap", SOURCE, "slice_skip",
                                 f"{slice_key}: http {resp.status_code}")
                    continue
                if kind == "pdf":
                    ok, reason = integrity_pdf(resp.content)
                else:
                    ok, reason = integrity_html(resp.content)
                if not ok:
                    record_doc_slice(LAYER, SOURCE, slice_key, "fail",
                                     reason=reason, url=url, bytes=len(resp.content))
                    continue
                ext = ".pdf" if kind == "pdf" else ".html"
                (raw_dir / f"{slice_key}{ext}").write_bytes(resp.content)
                record_doc_slice(LAYER, SOURCE, slice_key, "ok",
                                 url=url, kind=kind,
                                 bytes=len(resp.content), sha16=sha16(resp.content))
                time.sleep(0.8)
            except Exception as exc:
                record_doc_slice(LAYER, SOURCE, slice_key, "fail",
                                 error=str(exc), url=url)
                log_decision("bootstrap", SOURCE, "slice_skip",
                             f"{slice_key}: {exc}")

    write_last_extracted(SOURCE)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
