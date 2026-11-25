
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path
from typing import Callable

from _common import (
    DOCS_DIR,
    ensure_dir,
    fetch_to_file,
    http_get,
    write_manifest,
)


def fetch_openrtb_spec() -> dict:
    layer = "industry_reference"
    out_dir = ensure_dir(DOCS_DIR / "industry" / "openrtb")
    candidates = [
        ("OpenRTB-2-6_FINAL.pdf",
         "https://iabtechlab.com/wp-content/uploads/2022/04/OpenRTB-2-6_FINAL.pdf"),
        ("OpenRTB-2-6-202403.pdf",
         "https://iabtechlab.com/wp-content/uploads/2024/03/OpenRTB-2-6-202403.pdf"),
    ]
    entries = []
    for filename, url in candidates:
        try:
            meta = fetch_to_file(url, out_dir / filename, binary=True)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.0)
    manifest = write_manifest("openrtb_spec", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_iab_audience_taxonomy() -> dict:
    layer = "audience_taxonomy"
    out_dir = ensure_dir(DOCS_DIR / "industry" / "iab_audience")
    candidates = [
        ("audience-taxonomy.html",
         "https://iabtechlab.com/standards/audience-taxonomy/"),
        ("audience-taxonomy-1-1-spec.html",
         "https://iabtechlab.com/wp-content/uploads/2021/04/IABTL_Audience-Taxonomy_v1.1.xlsx"),
    ]
    entries = []
    for filename, url in candidates:
        try:
            binary = url.lower().endswith((".pdf", ".xlsx", ".zip"))
            meta = fetch_to_file(url, out_dir / filename, binary=binary)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.0)
    manifest = write_manifest("iab_audience_taxonomy", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_iab_content_taxonomy() -> dict:
    layer = "audience_taxonomy"
    out_dir = ensure_dir(DOCS_DIR / "industry" / "iab_content")
    candidates = [
        ("content-taxonomy.html",
         "https://iabtechlab.com/standards/content-taxonomy/"),
    ]
    entries = []
    for filename, url in candidates:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.0)
    manifest = write_manifest("iab_content_taxonomy", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_google_ads_help() -> dict:
    layer = "platform_policy"
    out_dir = ensure_dir(DOCS_DIR / "platform" / "google_ads")
    targets = [
        ("about-google-ads.html",       "https://support.google.com/google-ads/answer/6146252"),
        ("policies-overview.html",      "https://support.google.com/adspolicy/answer/6008942"),
        ("targeting-options.html",      "https://support.google.com/google-ads/answer/1704368"),
        ("attribution-models.html",     "https://support.google.com/google-ads/answer/6259715"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("google_ads_help", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_apple_search_ads_help() -> dict:
    layer = "platform_policy"
    out_dir = ensure_dir(DOCS_DIR / "platform" / "apple_search_ads")
    targets = [
        ("help.html",            "https://searchads.apple.com/help"),
        ("policies.html",        "https://searchads.apple.com/terms-of-service"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("apple_search_ads_help", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_huawei_appgallery_dev() -> dict:
    layer = "platform_policy"
    out_dir = ensure_dir(DOCS_DIR / "platform" / "huawei_appgallery")
    targets = [
        ("promote-overview.html",
         "https://developer.huawei.com/consumer/en/doc/distribution/app/agc-help-promote-0000001146287251"),
        ("search-ads.html",
         "https://developer.huawei.com/consumer/en/doc/distribution/app/agc-help-searchads-0000001146287257"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("huawei_appgallery_dev", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_cn_internet_ad_regulation() -> dict:
    layer = "regulation"
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "cn_ad_law")
    targets = [
        ("samr-internet-ad-2023.html",
         "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_4ee05a3def024c8d8b15e88e22a64f9b.html"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("cn_internet_ad_regulation", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_cac_personal_info() -> dict:
    layer = "regulation"
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "cac")
    targets = [
        ("pipl-2021.html",
         "http://www.cac.gov.cn/2021-08/20/c_1631050028355286.htm"),
        ("algorithm-rec-2022.html",
         "http://www.cac.gov.cn/2022-01/04/c_1642894606364259.htm"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("cac_personal_info", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_apple_att_framework() -> dict:
    layer = "regulation"
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "apple_att")
    targets = [
        ("att-overview.html",
         "https://developer.apple.com/documentation/apptrackingtransparency"),
        ("user-privacy.html",
         "https://developer.apple.com/app-store/user-privacy-and-data-use/"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("apple_att_framework", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_gdpr_adtech_guidance() -> dict:
    layer = "regulation"
    out_dir = ensure_dir(DOCS_DIR / "regulation" / "gdpr_adtech")
    targets = [
        ("edpb-online-tracking.html",
         "https://www.edpb.europa.eu/our-work-tools/our-documents/topic/online-tracking_en"),
        ("ico-cookies.html",
         "https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guide-to-pecr/cookies-and-similar-technologies/"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("gdpr_adtech_guidance", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_alibaba_onedata() -> dict:
    layer = "methodology_reference"
    out_dir = ensure_dir(DOCS_DIR / "methodology" / "onedata")
    targets = [
        ("onedata-overview.html",
         "https://www.alibabacloud.com/help/en/dataworks/user-guide/onedata-overview"),
        ("dataworks-modeling.html",
         "https://www.alibabacloud.com/help/en/dataworks/user-guide/overview-of-data-modeling"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("alibaba_onedata", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_huawei_datagov() -> dict:
    layer = "methodology_reference"
    out_dir = ensure_dir(DOCS_DIR / "methodology" / "huawei_datagov")
    targets = [
        ("data-governance.html",
         "https://www.huaweicloud.com/intl/en-us/zhishi/edits-1573533432683.html"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("huawei_datagov", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_dbt_docs() -> dict:
    layer = "methodology_reference"
    out_dir = ensure_dir(DOCS_DIR / "methodology" / "dbt")
    targets = [
        ("about.html",
         "https://docs.getdbt.com/docs/introduction"),
        ("modeling-overview.html",
         "https://docs.getdbt.com/best-practices/how-we-structure/1-guide-overview"),
        ("metrics.html",
         "https://docs.getdbt.com/docs/build/metrics-overview"),
        ("naming.html",
         "https://docs.getdbt.com/best-practices/how-we-structure/2-staging"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("dbt_docs", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


def fetch_feast_docs() -> dict:
    layer = "methodology_reference"
    out_dir = ensure_dir(DOCS_DIR / "methodology" / "feast")
    targets = [
        ("introduction.html",  "https://docs.feast.dev/"),
        ("concepts-entity.html",
         "https://docs.feast.dev/getting-started/concepts/entity"),
        ("concepts-feature-view.html",
         "https://docs.feast.dev/getting-started/concepts/feature-view"),
        ("concepts-feature-service.html",
         "https://docs.feast.dev/getting-started/concepts/feature-retrieval"),
    ]
    entries = []
    for filename, url in targets:
        try:
            meta = fetch_to_file(url, out_dir / filename)
            entries.append(meta)
        except Exception as exc:
            entries.append({"url": url, "error": repr(exc)})
        time.sleep(1.5)
    manifest = write_manifest("feast_docs", layer, entries)
    return {"saved": [e.get("saved_to") for e in entries if "saved_to" in e],
            "manifest": str(manifest)}


REGISTRY: dict[str, Callable[[], dict]] = {
    "openrtb_spec":               fetch_openrtb_spec,
    "iab_audience_taxonomy":      fetch_iab_audience_taxonomy,
    "iab_content_taxonomy":       fetch_iab_content_taxonomy,
    "google_ads_help":            fetch_google_ads_help,
    "apple_search_ads_help":      fetch_apple_search_ads_help,
    "huawei_appgallery_dev":      fetch_huawei_appgallery_dev,
    "cn_internet_ad_regulation":  fetch_cn_internet_ad_regulation,
    "cac_personal_info":          fetch_cac_personal_info,
    "apple_att_framework":        fetch_apple_att_framework,
    "gdpr_adtech_guidance":       fetch_gdpr_adtech_guidance,
    "alibaba_onedata":            fetch_alibaba_onedata,
    "huawei_datagov":             fetch_huawei_datagov,
    "dbt_docs":                   fetch_dbt_docs,
    "feast_docs":                 fetch_feast_docs,
}
