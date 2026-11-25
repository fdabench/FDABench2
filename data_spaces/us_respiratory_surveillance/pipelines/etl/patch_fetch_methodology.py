from __future__ import annotations

import time
from pathlib import Path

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

DOCS: list[tuple[str, str, str, str]] = [
    ("cdc_surveillance_methodology", "fluview_overview",       "html",
     "https://www.cdc.gov/fluview/overview/index.html"),
    ("cdc_surveillance_methodology", "fluview_surveillance_usmap", "html",
     "https://www.cdc.gov/fluview/surveillance/usmap.html"),
    ("cdc_surveillance_methodology", "rsv_net_methodology",    "html",
     "https://www.cdc.gov/rsv/php/surveillance/rsv-net.html"),
    ("cdc_surveillance_methodology", "respiratory_virus_data_landing", "html",
     "https://www.cdc.gov/respiratory-viruses/data/index.html"),
    ("cdc_surveillance_methodology", "covid_net_landing",      "html",
     "https://www.cdc.gov/covid/php/covid-net/index.html"),

    ("cdc_han_advisories", "han00498_rsv_southeast_2023",      "html",
     "https://www.cdc.gov/han/2023/han00498.html"),
    ("cdc_han_advisories", "han00499_nirsevimab_limited_2023", "html",
     "https://www.cdc.gov/han/2023/han00499.html"),
    ("cdc_han_advisories", "han00503_winter_respiratory_2023", "html",
     "https://www.cdc.gov/han/2023/han00503.html"),
    ("cdc_han_advisories", "han00506_h5n1_dairy_worker_2024",  "html",
     "https://www.cdc.gov/han/2024/han00506.html"),

    ("cdc_mmwr_rr",        "rr7202a1_acip_flu_2023_24",        "html",
     "https://www.cdc.gov/mmwr/volumes/72/rr/rr7202a1.htm"),
    ("cdc_mmwr_rr",        "rr7202a1_acip_flu_2023_24",        "pdf",
     "https://www.cdc.gov/mmwr/volumes/72/rr/pdfs/rr7202a1-H.pdf"),
    ("cdc_mmwr_rr",        "rr7305a1_acip_flu_2024_25",        "html",
     "https://www.cdc.gov/mmwr/volumes/73/rr/rr7305a1.htm"),
    ("cdc_mmwr_rr",        "rr7305a1_acip_flu_2024_25",        "pdf",
     "https://www.cdc.gov/mmwr/volumes/73/rr/pdfs/rr7305a1-H.pdf"),

    ("fda_rsv_approvals",  "arexvy_first_rsv_vaccine_may2023", "html",
     "https://www.fda.gov/news-events/press-announcements/fda-approves-first-respiratory-syncytial-virus-rsv-vaccine"),
    ("fda_rsv_approvals",  "abrysvo_maternal_rsv_aug2023",     "html",
     "https://www.fda.gov/news-events/press-announcements/fda-approves-first-vaccine-pregnant-individuals-prevent-rsv-infants"),
    ("fda_rsv_approvals",  "beyfortus_nirsevimab_jul2023",     "html",
     "https://www.fda.gov/news-events/press-announcements/fda-approves-new-drug-prevent-rsv-babies-and-toddlers"),
    ("fda_rsv_approvals",  "mresvia_landing_2024",             "html",
     "https://www.fda.gov/vaccines-blood-biologics/vaccines/mresvia"),
]

LAYER = "public_health_communication"


def run() -> None:
    headers = {"User-Agent": "archive-collector us_respiratory_surveillance"}
    fetched: dict[str, int] = {}
    with httpx.Client(headers=headers, timeout=60, follow_redirects=True) as client:
        for source_id, slice_key, kind, url in DOCS:
            doc_dir = SCENARIO_ROOT / "output" / "documents" / LAYER / source_id
            raw_dir = doc_dir / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            manifest = doc_manifest_path(LAYER, source_id)
            ext = ".pdf" if kind == "pdf" else ".html"
            full_key = f"{slice_key}{ext}"
            if already_ok(manifest, source_id, full_key):
                continue
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200:
                    record_doc_slice(LAYER, source_id, full_key, "fail",
                                     reason=f"http_{resp.status_code}", url=url)
                    log_decision("bootstrap", source_id, "slice_skip",
                                 f"{full_key}: http {resp.status_code}")
                    continue
                if kind == "pdf":
                    ok, reason = integrity_pdf(resp.content)
                else:
                    ok, reason = integrity_html(resp.content)
                if not ok:
                    record_doc_slice(LAYER, source_id, full_key, "fail",
                                     reason=reason, url=url, bytes=len(resp.content))
                    log_decision("bootstrap", source_id, "integrity_fail",
                                 f"{full_key}: {reason}")
                    continue
                (raw_dir / full_key).write_bytes(resp.content)
                record_doc_slice(LAYER, source_id, full_key, "ok",
                                 url=url, kind=kind,
                                 bytes=len(resp.content), sha16=sha16(resp.content))
                fetched[source_id] = fetched.get(source_id, 0) + 1
                time.sleep(0.7)
            except Exception as exc:
                record_doc_slice(LAYER, source_id, full_key, "fail",
                                 error=str(exc), url=url)
                log_decision("bootstrap", source_id, "slice_skip",
                             f"{full_key}: {exc}")

    for source_id in sorted(fetched):
        write_last_extracted(source_id)
        print(f"  {source_id}: +{fetched[source_id]} docs")
    if not fetched:
        print("  (no new docs fetched — all targets already ok)")


def main() -> None:
    run()


if __name__ == "__main__":
    main()
