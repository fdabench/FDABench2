from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    doc_raw_dir, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file, stream_to_file,
    integrity_check_pdf, integrity_check_html,
)

LAYER = "regulation"
SOURCE_ID = "usda_methodology_docs"

DOCS = [
    {
        "id": "nass_pub1554_understanding",
        "url": "https://www.nass.usda.gov/Education_and_Outreach/Understanding_Statistics/pub1554.pdf",
        "kind": "pdf",
    },
    {
        "id": "nass_strategic_plan",
        "url": "https://www.nass.usda.gov/About_NASS/Strategic_Plan/pdf/USDA_NASS_StrategicPlan_FY22-26.pdf",
        "kind": "pdf",
    },
    {
        "id": "usdm_methodology",
        "url": "https://droughtmonitor.unl.edu/About/AbouttheData/DroughtClassification.aspx",
        "kind": "html",
    },
    {
        "id": "usdm_change_log",
        "url": "https://droughtmonitor.unl.edu/About/AbouttheData/ChangeLog.aspx",
        "kind": "html",
    },
    {
        "id": "cftc_cot_explanatory_notes",
        "url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm",
        "kind": "html",
    },
    {
        "id": "cftc_cot_disaggregated_explanatory",
        "url": "https://www.cftc.gov/sites/default/files/idc/groups/public/@commitmentsoftraders/documents/file/disaggregatedcotexplanatorynot.pdf",
        "kind": "pdf",
    },
]


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        for doc in DOCS:
            slice_key = doc["id"]
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {slice_key}: cached"); continue
            try:
                ext = "pdf" if doc["kind"] == "pdf" else "html"
                dest = doc_raw_dir(LAYER, SOURCE_ID) / f"{doc['id']}.{ext}"
                stream_to_file(client, doc["url"], dest)
                if doc["kind"] == "pdf":
                    ok, reason = integrity_check_pdf(dest)
                else:
                    ok, reason = integrity_check_html(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=doc["url"], error=reason)
                    log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                                 f"{slice_key}: {reason}")
                    print(f"  {slice_key}: FAIL {reason}")
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=doc["url"], bytes=dest.stat().st_size,
                             sha16=sha16_file(dest))
                completed.append(slice_key)
                print(f"  {slice_key}: OK")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=doc["url"], error=str(exc)[:300])
                print(f"  {slice_key}: FAIL {exc}")

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail", docs=len(completed))


if __name__ == "__main__":
    main()
