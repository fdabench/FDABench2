
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_authoritative_pdfs import _append_manifest, fetch_one
from _common import SCENARIO_DIR, ensure_dir


TARGETS: list[tuple[str, str, str, str, int]] = [
    ("iab_techlab", "openrtb_v2_5_final",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/openrtb/master/OpenRTB%20v2.5%20FINAL.pdf",
     "pdf", 500_000),
    ("iab_techlab", "openrtb_repo_readme",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/openrtb/master/README.md",
     "md", 200),
    ("iab_techlab", "adcom_v1_0_final",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/AdCOM/main/AdCOM%20v1.0%20FINAL.md",
     "md", 30_000),
    ("iab_techlab", "vast_4_2_final",
     "https://iabtechlab.com/wp-content/uploads/2019/06/VAST_4.2_final_june26.pdf",
     "pdf", 300_000),
    ("iab_techlab", "ads_txt_1_1_spec",
     "https://iabtechlab.com/wp-content/uploads/2022/04/Ads.txt-1.1.pdf",
     "pdf", 80_000),
    ("iab_techlab", "sellers_json_spec_v1",
     "https://iabtechlab.com/wp-content/uploads/2019/07/Sellers.json_Final.pdf",
     "pdf", 80_000),
    ("iab_techlab", "gpp_consent_string_spec",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Global-Privacy-Platform/main/Core/Consent%20String%20Specification.md",
     "md", 5_000),
    ("iab_techlab", "taxonomies_repo_readme",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/README.md",
     "md", 500),

    ("w3c_ietf_specs", "rfc_6265_http_cookies",
     "https://datatracker.ietf.org/doc/html/rfc6265",
     "html", 50_000),
    ("w3c_ietf_specs", "rfc_6265bis_draft",
     "https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-rfc6265bis",
     "html", 30_000),
    ("w3c_ietf_specs", "w3c_dnt_tracking_pref",
     "https://www.w3.org/TR/tracking-dnt/",
     "html", 30_000),
    ("w3c_ietf_specs", "w3c_dcat_3",
     "https://www.w3.org/TR/vocab-dcat-3/",
     "html", 50_000),

    ("google_privacy_sandbox", "privacy_sandbox_overview",
     "https://privacysandbox.google.com/",
     "html", 5_000),
    ("google_privacy_sandbox", "topics_api_explainer",
     "https://raw.githubusercontent.com/patcg-individual-drafts/topics/main/README.md",
     "md", 5_000),
    ("google_privacy_sandbox", "protected_audience_fledge_explainer",
     "https://raw.githubusercontent.com/WICG/turtledove/main/FLEDGE.md",
     "md", 10_000),
    ("google_privacy_sandbox", "attribution_reporting_explainer",
     "https://raw.githubusercontent.com/WICG/attribution-reporting-api/main/README.md",
     "md", 10_000),

    ("apple_dev_docs", "skadnetwork_overview",
     "https://developer.apple.com/documentation/storekit/skadnetwork",
     "html", 5_000),
    ("apple_dev_docs", "app_store_review_guidelines",
     "https://developer.apple.com/app-store/review/guidelines/",
     "html", 50_000),

    ("microsoft_advertising", "ad_content_policies",
     "https://about.ads.microsoft.com/en-us/policies/ad-content-policies",
     "html", 10_000),
    ("meta_marketing_api", "marketing_api_overview",
     "https://developers.facebook.com/docs/marketing-apis/",
     "html", 5_000),
    ("amazon_ads", "advertising_policies",
     "https://advertising.amazon.com/help?entityId=ENTITY3Q5LIMT8PWMI",
     "html", 5_000),
    ("tiktok_ads", "ads_policies_help_center",
     "https://ads.tiktok.com/help/article/tiktok-advertising-policies-industry-entry?lang=en",
     "html", 5_000),

    ("eu_ai_act", "celex_32024r1689_html",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32024R1689",
     "html", 100_000),
    ("eu_ai_act", "celex_32024r1689_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32024R1689",
     "pdf", 500_000),
    ("eu_ai_act", "press_release_2024_08",
     "https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai",
     "html", 10_000),
    ("eu_dsa_dma", "dsa_celex_32022r2065_html",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32022R2065",
     "html", 100_000),
    ("eu_dsa_dma", "dma_celex_32022r1925_html",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32022R1925",
     "html", 100_000),
    ("gdpr_adtech_guidance", "gdpr_celex_32016r0679_html",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32016R0679",
     "html", 200_000),

    ("us_state_privacy", "ccpa_full_text_leginfo",
     "https://leginfo.legislature.ca.gov/faces/codes_displayText.xhtml?division=3.&part=4.&lawCode=CIV&title=1.81.5",
     "html", 30_000),
    ("us_state_privacy", "cpra_proposition_24",
     "https://oag.ca.gov/system/files/initiatives/pdfs/19-0021A1%20%28Consumer%20Privacy%20-%20Version%203%29_1.pdf",
     "pdf", 500_000),
    ("coppa_ftc", "coppa_rule_ecfr",
     "https://www.ecfr.gov/current/title-16/chapter-I/subchapter-C/part-312",
     "html", 20_000),
    ("coppa_ftc", "coppa_ftc_summary",
     "https://www.ftc.gov/legal-library/browse/rules/childrens-online-privacy-protection-rule-coppa",
     "html", 5_000),
    ("ftc_commercial_surveillance", "ftc_surveillance_anpr_2022",
     "https://www.ftc.gov/system/files/ftc_gov/pdf/p214500_commercial_surveillance_anpr_final.pdf",
     "pdf", 200_000),
    ("uk_online_safety", "act_2023_legislation_gov",
     "https://www.legislation.gov.uk/ukpga/2023/50/contents",
     "html", 20_000),

    ("china_cybersec_law", "csl_2017_english_digichina",
     "https://digichina.stanford.edu/work/translation-cybersecurity-law-of-the-peoples-republic-of-china-effective-june-1-2017/",
     "html", 30_000),
    ("china_cybersec_law", "dsl_2021_english_digichina",
     "https://digichina.stanford.edu/work/translation-data-security-law-of-the-peoples-republic-of-china-effective-sept-1-2021/",
     "html", 30_000),

    ("dbt_docs", "jaffle_shop_sources_yml",
     "https://raw.githubusercontent.com/dbt-labs/jaffle_shop/main/models/staging/sources.yml",
     "yaml", 200),
    ("dbt_docs", "jaffle_shop_schema_yml",
     "https://raw.githubusercontent.com/dbt-labs/jaffle_shop/main/models/schema.yml",
     "yaml", 300),
    ("dbt_docs", "dbt_core_readme",
     "https://raw.githubusercontent.com/dbt-labs/dbt-core/main/README.md",
     "md", 2_000),
    ("dbt_docs", "dbt_core_changelog_recent",
     "https://raw.githubusercontent.com/dbt-labs/dbt-core/main/CHANGELOG.md",
     "md", 5_000),
    ("feast_docs", "feast_example_repo_py",
     "https://raw.githubusercontent.com/feast-dev/feast/master/examples/quickstart/example_feature_repo/example_repo.py",
     "py", 500),
    ("feast_docs", "feast_changelog",
     "https://raw.githubusercontent.com/feast-dev/feast/master/CHANGELOG.md",
     "md", 5_000),
    ("apache_iceberg", "iceberg_overview_docs",
     "https://iceberg.apache.org/docs/latest/",
     "html", 20_000),
    ("apache_iceberg", "iceberg_spec_v2",
     "https://iceberg.apache.org/spec/",
     "html", 50_000),
    ("delta_lake", "delta_protocol_md",
     "https://raw.githubusercontent.com/delta-io/delta/master/PROTOCOL.md",
     "md", 30_000),
    ("schema_org_vocab", "schema_org_product_html",
     "https://schema.org/Product",
     "html", 20_000),
    ("schema_org_vocab", "schema_org_full_vocab_jsonld",
     "https://schema.org/version/latest/schemaorg-current-https.jsonld",
     "json", 1_000_000),

    ("amazon_query_product", "hf_esci_card",
     "https://huggingface.co/datasets/tasksource/esci",
     "html", 5_000),
    ("movielens_small", "hf_movielens_card",
     "https://huggingface.co/datasets/movielens",
     "html", 3_000),
    ("mind_news_rec", "hf_mind_large_x1_card",
     "https://huggingface.co/datasets/reczoo/MIND_large_x1",
     "html", 3_000),
    ("avazu_ctr", "kaggle_avazu_competition_landing",
     "https://www.kaggle.com/c/avazu-ctr-prediction",
     "html", 5_000),
    ("avazu_ctr", "kaggle_avazu_data_page",
     "https://www.kaggle.com/c/avazu-ctr-prediction/data",
     "html", 5_000),
    ("amazon_query_product", "kddcup2022_amazon_esci",
     "https://www.aicrowd.com/challenges/esci-challenge-for-improving-product-search",
     "html", 5_000),
    ("fdroid_catalog", "fdroid_index_v1_sample_json",
     "https://gitlab.com/fdroid/fdroidserver/-/raw/master/tests/repo/index-v1.json",
     "json", 2_000),
    ("itunes_search_api", "itunes_search_sample_response_json",
     "https://itunes.apple.com/search?term=ads&entity=software&limit=10&country=us",
     "json", 1_000),
    ("huawei_appgallery_dev", "appgallery_dev_help_index",
     "https://developer.huawei.com/consumer/en/doc/help/",
     "html", 2_000),
]


def main() -> int:
    import json
    import datetime as dt
    print(f"[v6] fetching {len(TARGETS)} corpus-expansion targets", flush=True)
    results = []
    for i, (sid, key, url, kind, mb) in enumerate(TARGETS, 1):
        try:
            ensure_dir(
                (SCENARIO_DIR / "output" / "documents"))
            rec = fetch_one(sid, key, url, kind, mb)
        except KeyError as e:
            print(f"  [{i:>2}/{len(TARGETS)}] {sid}/{key} -> SKIP unknown source: {e}", flush=True)
            results.append({"source_id": sid, "slice_key": key, "status": "unfetchable",
                            "reason": f"unknown_source_id_in_DOCUMENT_LAYERS"})
            continue
        status = rec.get("status")
        size = rec.get("bytes", 0)
        print(f"  [{i:>2}/{len(TARGETS)}] {sid}/{key}: {status} "
              f"({size/1000:.1f} KB)" if status in ("ok","wayback","already_present")
              else f"  [{i:>2}/{len(TARGETS)}] {sid}/{key}: {status} - {rec.get('reason','')}",
              flush=True)
        _append_manifest(sid, rec)
        results.append(rec)
        time.sleep(0.6)

    ok = [r for r in results if r.get("status") in ("ok", "wayback", "already_present")]
    bad = [r for r in results if r.get("status") == "unfetchable"]
    total_bytes = sum(r.get("bytes", 0) for r in ok)
    print(f"\n[v6 summary] captured {len(ok)}/{len(results)} "
          f"({total_bytes/1_000_000:.1f} MB); unfetchable {len(bad)}", flush=True)
    for r in bad:
        print(f"  unfetchable: {r.get('source_id')}/{r.get('slice_key')} - {r.get('reason','')}",
              flush=True)

    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_corpus_expansion_report.json"
    ensure_dir(report_path.parent)
    report_path.write_text(json.dumps({
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "attempts": len(results),
        "ok_count": len(ok),
        "unfetchable_count": len(bad),
        "total_bytes_captured": total_bytes,
        "results": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
