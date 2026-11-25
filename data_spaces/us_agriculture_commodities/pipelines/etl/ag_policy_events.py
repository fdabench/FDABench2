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

LAYER = "events"
SOURCE_ID = "ag_policy_events"

EVENTS = [
    {
        "id": "rfs_set_rule_2023_final",
        "url": "https://www.federalregister.gov/documents/2023/07/12/2023-13462/renewable-fuel-standard-rfs-program-rfs-annual-rules",
        "kind": "html",
        "binding_keywords": ["renewable", "fuel", "standard", "set"],
    },
    {
        "id": "farm_bill_extension_2024",
        "url": "https://www.federalregister.gov/documents/2024/12/05/2024-28518/agriculture-improvement-act-of-2018-extension-fy2025",
        "kind": "html",
        "binding_keywords": ["farm", "bill", "extension"],
    },
    {
        "id": "usda_climate_smart_partnerships_2022",
        "url": "https://www.federalregister.gov/documents/2022/02/07/2022-02497/notice-of-funding-availability-partnerships-for-climate-smart-commodities",
        "kind": "html",
        "binding_keywords": ["climate-smart", "partnerships"],
    },
    {
        "id": "drought_monitor_2024_methodology_update",
        "url": "https://droughtmonitor.unl.edu/About/AbouttheData/ChangeLog.aspx",
        "kind": "html",
        "binding_keywords": ["drought", "monitor", "change"],
    },
    {
        "id": "ag_census_2022_release",
        "url": "https://www.nass.usda.gov/AgCensus/",
        "kind": "html",
        "binding_keywords": ["census", "agriculture", "2022"],
    },
    {
        "id": "cftc_cot_format_review_2023",
        "url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm",
        "kind": "html",
        "binding_keywords": ["cot", "explanatory", "notes"],
    },
    {
        "id": "china_retaliatory_tariffs_2024",
        "url": "https://ustr.gov/about-us/policy-offices/press-office/press-releases/2024/september/ustr-finalizes-action-china-tariffs-following-statutory-four-year-review",
        "kind": "html",
        "binding_keywords": ["china", "tariff", "retaliation"],
    },
]


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    completed: list[str] = []
    binds_log = []
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120) as client:
        for ev in EVENTS:
            slice_key = ev["id"]
            if already_ok(LAYER, SOURCE_ID, slice_key):
                print(f"  {slice_key}: cached"); continue
            try:
                ext = "pdf" if ev["kind"] == "pdf" else "html"
                dest = doc_raw_dir(LAYER, SOURCE_ID) / f"{ev['id']}.{ext}"
                stream_to_file(client, ev["url"], dest)
                if ev["kind"] == "pdf":
                    ok, reason = integrity_check_pdf(dest)
                else:
                    ok, reason = integrity_check_html(dest)
                if not ok:
                    record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                                 url=ev["url"], error=reason)
                    log_decision("bootstrap", SOURCE_ID, "integrity_fail",
                                 f"{slice_key}: {reason}")
                    print(f"  {slice_key}: FAIL {reason}")
                    continue
                record_slice(LAYER, SOURCE_ID, slice_key, "ok",
                             url=ev["url"], bytes=dest.stat().st_size,
                             sha16=sha16_file(dest),
                             binds_demand=[f"timeline:{ev['id']}"])
                completed.append(slice_key)
                print(f"  {slice_key}: OK")
            except Exception as exc:
                record_slice(LAYER, SOURCE_ID, slice_key, "fail",
                             url=ev["url"], error=str(exc)[:300])
                print(f"  {slice_key}: FAIL {exc}")

    log_bootstrap(SOURCE_ID, "ok" if completed else "fail", events=len(completed))


if __name__ == "__main__":
    main()
