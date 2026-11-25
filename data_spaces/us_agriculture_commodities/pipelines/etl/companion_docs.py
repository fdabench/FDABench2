from __future__ import annotations

import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _collect import (
    DATASETS, fetch_with_retry, record_slice, log_decision,
    log_bootstrap, already_ok, sha16_file,
    integrity_check_pdf, integrity_check_html, stream_to_file,
)


COMPANIONS: list[tuple[str, str, str, str]] = [
    ("crop_progress", "nass_crop_progress_weekly", "schema",
     "https://www.nass.usda.gov/Publications/National_Crop_Progress/Terms_and_Definitions/index.php"),
    ("crop_progress", "nass_crop_progress_weekly", "schema",
     "https://www.nass.usda.gov/Surveys/Guide_to_NASS_Surveys/Crop_Progress_and_Condition/index.php"),
    ("crop_progress", "nass_crop_progress_weekly", "domain",
     "https://www.nass.usda.gov/Publications/National_Crop_Progress/index.php"),
    ("crop_progress", "nass_crop_progress_weekly", "schema",
     "https://quickstats.nass.usda.gov/src/glossary.pdf"),

    ("production", "nass_quickstats_annual", "schema",
     "https://quickstats.nass.usda.gov/src/glossary.pdf"),
    ("production", "nass_quickstats_annual", "schema",
     "https://quickstats.nass.usda.gov/api"),
    ("production", "nass_quickstats_annual", "domain",
     "https://www.nass.usda.gov/Education_and_Outreach/Understanding_Statistics/index.php"),
    ("prices", "nass_quickstats_annual", "domain",
     "https://www.nass.usda.gov/Statistics_by_Subject/index.php?sector=ECONOMICS"),

    ("futures_positioning", "cftc_cot_weekly", "schema",
     "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ExplanatoryNotes/index.htm"),
    ("futures_positioning", "cftc_cot_weekly", "schema",
     "https://www.cftc.gov/MarketReports/CommitmentsofTraders/DisaggregatedExplanatoryNotes/index.htm"),
    ("futures_positioning", "cftc_cot_weekly", "schema",
     "https://www.cftc.gov/sites/default/files/idc/groups/public/@commitmentsoftraders/documents/file/disaggregatedcotexplanatorynot.pdf"),
    ("futures_positioning", "cftc_cot_weekly", "domain",
     "https://www.cftc.gov/MarketReports/CommitmentsofTraders/AbouttheCOTReports/index.htm"),
    ("futures_positioning", "cftc_cot_weekly", "schema",
     "https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm"),

    ("global_trade", "fas_psd_monthly", "schema",
     "https://apps.fas.usda.gov/psdonline/circulars/production.pdf"),

    ("drought", "us_drought_monitor_weekly", "schema",
     "https://droughtmonitor.unl.edu/About/AbouttheData/DroughtClassification.aspx"),
    ("drought", "us_drought_monitor_weekly", "schema",
     "https://droughtmonitor.unl.edu/About/AbouttheData.aspx"),
    ("drought", "us_drought_monitor_weekly", "notes",
     "https://droughtmonitor.unl.edu/About/AbouttheData/ChangestotheDataFlow.aspx"),
    ("drought", "us_drought_monitor_weekly", "domain",
     "https://droughtmonitor.unl.edu/About/AbouttheUSDM.aspx"),

    ("farm_income", "ers_farm_income_annual", "schema",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/general-documentation/"),
    ("farm_income", "ers_farm_income_annual", "schema",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/documentation-for-the-farm-sector-cash-receipts-estimation/"),
    ("farm_income", "ers_farm_income_annual", "schema",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/documentation-for-the-farm-sector-balance-sheet/"),
    ("farm_income", "ers_farm_income_annual", "schema",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/documentation-for-the-farm-sector-financial-ratios/"),
    ("farm_income", "ers_farm_income_annual", "domain",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/faqs/"),
    ("farm_income", "ers_farm_income_annual", "notes",
     "https://www.ers.usda.gov/data-products/farm-income-and-wealth-statistics/update-and-revision-history/"),
    ("farm_income", "ers_farm_income_annual", "schema",
     "https://www.ers.usda.gov/topics/farm-economy/farm-sector-income-finances/farm-sector-income-forecast"),

    ("outlook", "wasde_monthly", "schema",
     "https://www.usda.gov/about-usda/general-information/staff-offices/office-chief-economist/commodity-markets/wasde-report"),
    ("outlook", "wasde_monthly", "domain",
     "https://www.usda.gov/oce/commodity/wasde"),
]


def doc_dir(layer: str, source_id: str, kind: str) -> Path:
    folder = "schema" if kind == "schema" else "notes"
    p = DATASETS.parent / "documents" / layer / source_id / folder
    p.mkdir(parents=True, exist_ok=True)
    return p


def fname_from_url(url: str) -> str:
    base = url.rstrip("/").split("/")[-1] or "index"
    if "?" in base:
        base = base.split("?")[0]
    if not base.endswith((".pdf", ".html", ".htm", ".aspx", ".php")):
        base = base + ".html"
    if base.endswith((".aspx", ".php")):
        base = base.rsplit(".", 1)[0] + ".html"
    return base


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 datacollect/us_agriculture_commodities"}
    ok = fail = 0
    with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client:
        for layer, source_id, kind, url in COMPANIONS:
            slice_key = f"companion:{kind}:{url.split('://',1)[-1]}"
            if already_ok(layer, source_id, slice_key):
                ok += 1
                continue
            dest = doc_dir(layer, source_id, kind) / fname_from_url(url)
            try:
                resp = fetch_with_retry(client, "GET", url)
                if resp.status_code != 200 or not resp.content:
                    record_slice(layer, source_id, slice_key, "fail",
                                 url=url, error=f"HTTP {resp.status_code}")
                    fail += 1
                    continue
                dest.write_bytes(resp.content)
                size = dest.stat().st_size
                bad = None
                if dest.suffix.lower() == ".pdf":
                    okflag, why = integrity_check_pdf(dest)
                    if not okflag: bad = why
                else:
                    okflag, why = integrity_check_html(dest)
                    if not okflag: bad = why
                if bad:
                    record_slice(layer, source_id, slice_key, "fail",
                                 url=url, bytes=size, error=bad)
                    fail += 1
                    continue
                record_slice(layer, source_id, slice_key, "ok",
                             url=url, kind=kind, bytes=size,
                             sha16=sha16_file(dest), path=str(dest))
                ok += 1
                print(f"  OK  {layer}/{source_id}/{kind}: {dest.name} ({size:,} B)")
            except Exception as exc:
                record_slice(layer, source_id, slice_key, "fail",
                             url=url, error=str(exc)[:200])
                fail += 1
                print(f"  FAIL {url}: {str(exc)[:80]}")

    log_bootstrap("companion_docs", "ok" if ok else "fail",
                  ok=ok, fail=fail, total=len(COMPANIONS))
    print(f"\ncompanion_docs: {ok} OK / {fail} FAIL of {len(COMPANIONS)}")


if __name__ == "__main__":
    main()
