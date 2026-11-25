from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import httpx

from _collect import (
    SCENARIO_ROOT,
    already_ok,
    fetch_with_retry,
    log_bootstrap,
    log_decision,
    record_slice,
)

LAYER = "regulation"
DOCS_ROOT = SCENARIO_ROOT / "output" / "documents" / LAYER

NYC_TLC_BASE = "https://www.nyc.gov"

TLC_PRESS_PATHS = [
    "/assets/tlc/downloads/pdf/press_releases/press_release_01_12_2023.pdf",
    "/assets/tlc/downloads/pdf/press_releases/press_release_03_30_2023.pdf",
    "/assets/tlc/downloads/pdf/press_releases/press_release_04_10_2023.pdf",
    "/assets/tlc/downloads/pdf/press_releases/press-release-04-25-2023.pdf",
    "/assets/tlc/downloads/pdf/press_releases/press-release-12-21-2023.pdf",
]

TLC_MEETING_PATHS = [
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_01_11_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_01_25_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_02_08_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_03_01_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_03_08_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_04_19_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_05_03_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_08_09_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_08_23_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_09_13_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_09_20_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_10_18_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_11_29_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_03_06_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_05_08_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_06_12_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_08_14_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_10_10_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_10_16_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_12_11_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_01_09_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_01_29_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_02_05_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_03_12_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_03_26_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_04_30_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_06_25_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_07_16_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_09_03_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_09_17_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_12_03_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/transcript_12_17_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_01_25_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_03_08_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_05_03_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_09_13_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_10_18_23.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_03_06_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_06_12_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_08_14_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_10_16_24.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_01_29_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_03_26_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_04_30_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_06_25_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/minutes_09_17_25.pdf",
    "/assets/tlc/downloads/About/commission_meeting_transcript/commission_meeting_transcript_01_22_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_03_01_23.pdf",
    "/assets/tlc/downloads/pdf/presentation_05_03_23.pdf",
    "/assets/tlc/downloads/pdf/presentation_09_20_23.pdf",
    "/assets/tlc/downloads/pdf/presentation_03_06_24.pdf",
    "/assets/tlc/downloads/pdf/presentation_08_14_24.pdf",
    "/assets/tlc/downloads/pdf/presentation_12_11_24.pdf",
    "/assets/tlc/downloads/pdf/presentation_01_09_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_01_22_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_02_05_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_03_12_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_04_30_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_09_17_25.pdf",
    "/assets/tlc/downloads/pdf/presentation_12_03_25.pdf",
]

MTA_DOC_URLS = [
    ("https://www.mta.info/document/127761", "pdf",
     "tmrb_congestion_pricing_in_new_york.pdf"),
    ("https://www.mta.info/document/142706", "pdf",
     "cbd_tolling_program_reevaluation_executive_summary.pdf"),
    ("https://www.mta.info/document/110751", "pdf",
     "cbd_tolling_program_final_environmental_assessment.pdf"),
    ("https://www.mta.info/document/114186", "pdf",
     "cbd_tolling_program_finding_of_no_significant_impact.pdf"),
    ("https://www.mta.info/document/110916", "pdf",
     "cbd_tolling_program_draft_finding_of_no_significant_impact.pdf"),
    ("https://www.mta.info/press-release/mta-announces-receipt-of-traffic-mobility-review-board-recommendations-congestion",
     "html", "mta_pr_tmrb_recommendations.html"),
    ("https://www.mta.info/press-release/environmental-assessment-details-effects-of-proposed-congestion-pricing-program",
     "html", "mta_pr_environmental_assessment.html"),
    ("https://www.mta.info/press-release/icymi-six-months-governor-hochul-highlights-success-of-congestion-pricing-traffic",
     "html", "mta_pr_six_months_success.html"),
    ("https://www.mta.info/press-release/icymi-less-traffic-better-transit-its-first-anniversary-governor-hochul-celebrates",
     "html", "mta_pr_first_anniversary.html"),
    ("https://congestionreliefzone.mta.info/home", "html",
     "mta_congestion_relief_zone_home.html"),
    ("https://new.mta.info/project/CBDTP/traffic-mobility-review-board", "html",
     "mta_tmrb_project_page.html"),
]

FED_REGISTER_URLS = [
    ("https://www.federalregister.gov/documents/2023/06/28/2023-13709/notice-of-final-federal-agency-actions-on-the-central-business-district-tolling-program-new-york-new",
     "html", "fed_register_2023-13709_cbd_final_agency_actions.html"),
]

NYS_GOVERNOR_URLS = [
    ("https://www.governor.ny.gov/news/governor-hochul-announces-first-nation-congestion-pricing-will-move-forward-improving-air",
     "html", "hochul_first_in_nation_announce.html"),
    ("https://www.governor.ny.gov/news/governor-hochul-announces-central-business-district-tolling-program-final-environmental",
     "html", "hochul_cbd_final_ea_fonsi_announce.html"),
    ("https://www.governor.ny.gov/news/what-they-are-saying-governor-hochul-announces-pause-congestion-pricing-address-rising-cost",
     "html", "hochul_pause_announce_2024_06.html"),
    ("https://www.governor.ny.gov/news/six-months-governor-hochul-highlights-success-congestion-pricing-traffic-down-business-and",
     "html", "hochul_six_months_success.html"),
    ("https://www.governor.ny.gov/news/less-traffic-better-transit-its-first-anniversary-governor-hochul-celebrates-transformational",
     "html", "hochul_first_anniversary_celebrate.html"),
]

NJ_LITIGATION_URLS = [
    ("https://www.nj.gov/governor/news/news/562023/20230721a.shtml", "html",
     "nj_murphy_lawsuit_announce_2023_07_21.html"),
    ("https://www.nj.gov/governor/news/news/562024/20240116a.shtml", "html",
     "nj_murphy_amended_complaint_2024_01_16.html"),
    ("https://www.nj.gov/governor/news/news/562025/approved/20250127b.shtml", "html",
     "nj_murphy_new_claims_2025_01_27.html"),
    ("https://newjerseymonitor.com/wp-content/uploads/2023/11/Sokolich-v.-DOT.pdf", "pdf",
     "sokolich_v_dot_complaint_2023_11.pdf"),
    ("https://newjerseymonitor.com/wp-content/uploads/2025/01/12-31-24-Brief-order-to-show-cause-congestion-pricing.pdf",
     "pdf", "nj_brief_order_to_show_cause_2024_12_31.pdf"),
    ("https://www.nysd.uscourts.gov/sites/default/files/2026-03/25cv1413%20Opinion%203.3.26.pdf",
     "pdf", "sdny_25cv1413_opinion_2026_03_03.pdf"),
]

IBO_URLS = [
    ("https://ibo.nyc.ny.us/iboreports/fare-play-considerations-for-exempting-yellow-taxis-from-a-congestion-pricing-surcharge-february-2024.pdf",
     "pdf", "ibo_fare_play_yellow_taxi_cp_exemption_2024_02.pdf"),
    ("https://www.ibo.nyc.ny.us/pressreleases/press-release-congestion-pricing-exemptions-february-2024.pdf",
     "pdf", "ibo_pr_congestion_pricing_exemptions_2024_02.pdf"),
]

NYS_COMPTROLLER_URLS = [
    ("https://www.osc.ny.gov/press/releases/2024/05/dinapoli-mta-faces-growing-risks-its-capital-funding",
     "html", "osc_mta_capital_funding_risks_2024_05.html"),
    ("https://www.osc.ny.gov/press/releases/2024/06/dinapoli-no-good-options-mta-manage-hole-capital-funding",
     "html", "osc_mta_no_good_options_2024_06.html"),
    ("https://www.osc.ny.gov/press/releases/2024/09/dinapoli-report-assesses-mtas-capital-needs-and-funding-scenarios",
     "html", "osc_mta_capital_needs_2024_09.html"),
    ("https://www.osc.ny.gov/press/releases/2024/10/dinapoli-mta-budget-gaps-return",
     "html", "osc_mta_budget_gaps_return_2024_10.html"),
    ("https://www.osc.ny.gov/reports/annual-update-metropolitan-transportation-authoritys-debt-profile-may-2024",
     "html", "osc_mta_debt_profile_2024_05.html"),
]

TLC_INDUSTRY_NOTICE_PATHS = [
    f"/assets/tlc/downloads/pdf/industry-notices/industry_notice_{yy}_{mm:02d}_english.pdf"
    for yy in ["23", "24", "25", "26"]
    for mm in range(1, 13)
]
TLC_INDUSTRY_NOTICE_PATHS = [
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_01_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_02_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_03_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_04_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_05_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_06_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_07_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_08_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_09_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_23_10_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_01_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_02_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_03_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_06_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_07_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_08_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_09_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_10_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_25_01_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_25_02_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_25_03_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_26_01_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_26_02_english.pdf",
    "/assets/tlc/downloads/pdf/industry-notices/industry_notice_26_03_english.pdf",
]

TLC_RULES_URLS = [
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/rule_book_current_chapter_59.pdf",
     "pdf", "tlc_rule_book_chapter_59_for_hire_service.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/rule_book_current_chapter_80.pdf",
     "pdf", "tlc_rule_book_chapter_80_drivers.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/FHV_Driver_Pay_Adopted_Rule_11_15_22.pdf",
     "pdf", "fhv_driver_pay_adopted_rule_2022_11_15.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/proposed_amendment_of_driver_pay_rules_for_hvfhs.pdf",
     "pdf", "proposed_amendment_driver_pay_rules_hvfhs.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/driver_pay_rules_6_6_25.pdf",
     "pdf", "driver_pay_rules_2025_06_06.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/tlc_driver_minimum_pay_rule_amendment.pdf",
     "pdf", "tlc_driver_minimum_pay_rule_amendment.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/driver_expense_report.pdf",
     "pdf", "driver_expense_report_parrott_2024_12.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/driver_supplemental_report.pdf",
     "pdf", "driver_expense_supplemental_report.pdf"),
    ("https://www.nyc.gov/assets/tlc/downloads/pdf/annual_report_2024.pdf",
     "pdf", "tlc_annual_report_2024.pdf"),
    ("https://rules.cityofnewyork.us/rule/minimum-driver-payment-for-high-volume-for-hire-services/",
     "html", "nyc_rules_minimum_driver_payment_hvfhs.html"),
    ("https://rules.cityofnewyork.us/rule/driver-minimum-pay-rule-amendment/",
     "html", "nyc_rules_driver_minimum_pay_rule_amendment.html"),
]

MTA_FARE_SERVICE_URLS = [
    ("https://www.mta.info/press-release/mta-board-adopts-fare-and-toll-increases-take-effect-august",
     "html", "mta_pr_2023_fare_hike_290_aug.html"),
    ("https://www.mta.info/document/118601", "pdf",
     "mta_new_fare_info_effective_2023_08_20.pdf"),
    ("https://www.mta.info/document/115391", "pdf",
     "mta_2023_fare_change_materials_2023_07_19.pdf"),
    ("https://www.mta.info/transparency/public-hearings/mta-fares-tolls-2023",
     "html", "mta_2023_fares_tolls_public_hearings.html"),
    ("https://www.mta.info/press-release/mta-sunset-metrocard-sales-end-of-year",
     "html", "mta_pr_metrocard_sunset_2025.html"),
    ("https://www.mta.info/press-release/metrocard-sales-slated-end-dec-31-mta-reminds-customers-of-102-opportunities-transfer",
     "html", "mta_pr_metrocard_sales_end_dec_31.html"),
    ("https://www.mta.info/press-release/mta-board-adopts-fare-and-toll-increases-take-effect-january-2026",
     "html", "mta_pr_2026_fare_hike.html"),
    ("https://www.mta.info/press-release/mta-announces-service-changes-4-5-6-lines-two-weekends-august",
     "html", "mta_pr_4_5_6_lines_aug_2025.html"),
    ("https://www.mta.info/article/service-changes-c-and-d-lines-december-2024-and-january-2025",
     "html", "mta_article_acd_lines_dec24_jan25.html"),
    ("https://www.mta.info/article/weeknight-and-weekend-service-changes-g-line-summer-2025",
     "html", "mta_article_g_line_summer_2025.html"),
]

GROUPS = [
    ("tlc_press_releases",
     [(NYC_TLC_BASE + p, "pdf", p.rsplit("/", 1)[-1]) for p in TLC_PRESS_PATHS]),
    ("tlc_commission_minutes",
     [(NYC_TLC_BASE + p, "pdf", p.rsplit("/", 1)[-1]) for p in TLC_MEETING_PATHS]),
    ("tlc_industry_notices",
     [(NYC_TLC_BASE + p, "pdf", p.rsplit("/", 1)[-1])
      for p in TLC_INDUSTRY_NOTICE_PATHS]),
    ("tlc_rule_books_and_minpay", TLC_RULES_URLS),
    ("mta_fare_service_changes", MTA_FARE_SERVICE_URLS),
    ("mta_cbd_pricing_docs", MTA_DOC_URLS),
    ("federal_register_cbd_actions", FED_REGISTER_URLS),
    ("nys_governor_cbd_actions", NYS_GOVERNOR_URLS),
    ("cbd_pricing_litigation", NJ_LITIGATION_URLS),
    ("nyc_ibo_mobility_reports", IBO_URLS),
    ("nys_comptroller_mta_reports", NYS_COMPTROLLER_URLS),
]

SUSPECT_BUFFER_BOUNDARIES = [512 * 1024, 1024 * 1024, 2 * 1024 * 1024,
                             4 * 1024 * 1024, 8 * 1024 * 1024]


def _looks_buffer_truncated(n: int) -> bool:
    return any(abs(n - b) <= 256 for b in SUSPECT_BUFFER_BOUNDARIES)


def _validate_pdf(body: bytes) -> str | None:
    if len(body) < 1024:
        return f"pdf_too_small({len(body)})"
    tail = body[-1024:]
    if b"%%EOF" not in tail:
        return "pdf_missing_eof"
    if _looks_buffer_truncated(len(body)):
        return f"pdf_buffer_boundary({len(body)})"
    return None


def _strip_html(body: bytes) -> str:
    text = body.decode("utf-8", errors="ignore")
    text = re.sub(r"(?is)<script[^>]*>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style[^>]*>.*?</style>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _validate_html(body: bytes) -> str | None:
    visible = _strip_html(body)
    if len(visible.encode("utf-8")) < 4096:
        return f"html_visible_text_short({len(visible)}b)"
    if _looks_buffer_truncated(len(body)):
        return f"html_buffer_boundary({len(body)})"
    return None


def _validate(kind: str, body: bytes) -> str | None:
    if kind == "pdf":
        return _validate_pdf(body)
    if kind == "html":
        return _validate_html(body)
    return None


def _slice_key(url: str, kind: str) -> str:
    h = hashlib.sha1(url.encode()).hexdigest()[:12]
    return f"{kind}:{h}"


def _try_fetch(client: httpx.Client, url: str, kind: str
               ) -> tuple[bytes | None, str | None]:
    try:
        resp = fetch_with_retry(client, "GET", url)
        if resp.status_code >= 400:
            return None, f"http_{resp.status_code}"
        body = resp.content
        verr = _validate(kind, body)
        if verr:
            return None, f"integrity:{verr}"
        return body, None
    except Exception as exc:
        return None, str(exc).split("\n")[0][:200]


def _wayback_url(url: str) -> str:
    return f"https://web.archive.org/web/2025id_/{url}"


def fetch_group(client: httpx.Client, source_id: str,
                items: list[tuple[str, str, str]]) -> dict:
    out_dir = DOCS_ROOT / source_id
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = fail = skipped = 0
    for url, kind, name in items:
        slice_key = _slice_key(url, kind)
        if already_ok(LAYER, source_id, slice_key):
            skipped += 1
            continue
        body, err = _try_fetch(client, url, kind)
        used_url = url
        if err:
            wb = _wayback_url(url)
            wb_body, wb_err = _try_fetch(client, wb, kind)
            if wb_body is not None:
                body, err = wb_body, None
                used_url = wb
        if err:
            record_slice(LAYER, source_id, slice_key, "fail",
                         url=url, error=err)
            log_decision("bootstrap", source_id, "slice_skip",
                         f"{url}: {err}")
            print(f"  [{source_id}] FAIL {name}: {err}", flush=True)
            fail += 1
            continue
        dest = out_dir / name
        dest.write_bytes(body)
        record_slice(LAYER, source_id, slice_key, "ok",
                     url=used_url, bytes=len(body),
                     sha16=hashlib.sha256(body).hexdigest()[:16],
                     saved_as=str(dest.relative_to(SCENARIO_ROOT)),
                     via=("wayback" if used_url != url else "direct"),
                     origin_url=url)
        via = " (wayback)" if used_url != url else ""
        print(f"  [{source_id}] ok {name} bytes={len(body)/1e3:.1f}KB{via}",
              flush=True)
        ok += 1
    return {"ok": ok, "fail": fail, "skipped": skipped}


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    only = set(argv) if argv else None
    headers = {
        "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/124.0.0.0 Safari/537.36"),
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "application/pdf,image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
    }
    with httpx.Client(headers=headers, timeout=60,
                      follow_redirects=True) as client:
        for source_id, items in GROUPS:
            if only and source_id not in only:
                continue
            print(f"== {source_id} ({len(items)} items) ==", flush=True)
            stats = fetch_group(client, source_id, items)
            log_bootstrap(source_id, "completed_run", **stats)
            print(f"  -> {stats}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
