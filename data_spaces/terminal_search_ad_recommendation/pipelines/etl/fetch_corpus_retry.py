
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_authoritative_pdfs import _append_manifest, fetch_one
from _common import SCENARIO_DIR, ensure_dir, DOCUMENT_LAYERS


RETRY_TARGETS: list[tuple[str, str, str, str, int]] = [
    ("iab_techlab", "openrtb_v2_5_iab_direct",
     "https://www.iab.com/wp-content/uploads/2016/03/OpenRTB-API-Specification-Version-2-5-FINAL.pdf",
     "pdf", 500_000),
    ("google_privacy_sandbox", "attribution_reporting_explainer_v2",
     "https://raw.githubusercontent.com/WICG/attribution-reporting-api/main/README.md",
     "md", 2_000),
    ("dbt_docs", "jaffle_shop_duckdb_sources_yml",
     "https://raw.githubusercontent.com/dbt-labs/jaffle_shop_duckdb/main/models/staging/jaffle_shop/__sources.yml",
     "yaml", 200),
    ("dbt_docs", "dbt_utils_readme",
     "https://raw.githubusercontent.com/dbt-labs/dbt-utils/main/README.md",
     "md", 2_000),
    ("dbt_docs", "dbt_expectations_readme",
     "https://raw.githubusercontent.com/calogica/dbt-expectations/main/README.md",
     "md", 5_000),
    ("feast_docs", "feast_example_repo_py_local_template",
     "https://raw.githubusercontent.com/feast-dev/feast/master/sdk/python/feast/templates/local/feature_repo/example_repo.py",
     "py", 500),
    ("feast_docs", "feast_local_yaml_template",
     "https://raw.githubusercontent.com/feast-dev/feast/master/sdk/python/feast/templates/local/feature_repo/feature_store.yaml",
     "yaml", 50),
    ("china_cybersec_law", "dsl_2021_digichina_v2",
     "https://digichina.stanford.edu/work/translation-data-security-law-of-the-peoples-republic-of-china/",
     "html", 30_000),

    ("w3c_ietf_specs", "w3c_json_ld_11",
     "https://www.w3.org/TR/json-ld11/",
     "html", 100_000),
    ("apache_iceberg", "iceberg_evolution_spec",
     "https://iceberg.apache.org/spec/#evolution",
     "html", 30_000),
    ("ftc_commercial_surveillance", "nist_privacy_framework_v1_pdf",
     "https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.01162020.pdf",
     "pdf", 500_000),
    ("ftc_commercial_surveillance", "nist_ai_rmf_1_0_pdf",
     "https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf",
     "pdf", 500_000),
    ("google_privacy_sandbox", "eff_floc_critique_2021",
     "https://www.eff.org/deeplinks/2021/03/googles-floc-terrible-idea",
     "html", 10_000),
    ("google_privacy_sandbox", "brave_disables_floc_2021",
     "https://brave.com/web-standards-at-brave/4-floc/",
     "html", 5_000),
    ("apache_iceberg", "iceberg_table_spec_md",
     "https://raw.githubusercontent.com/apache/iceberg/main/format/spec.md",
     "md", 50_000),
    ("delta_lake", "delta_io_overview_html",
     "https://delta.io/",
     "html", 10_000),
    ("iab_techlab", "tcf_v2_2_string_format",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/GDPR-Transparency-and-Consent-Framework/master/TCFv2/IAB%20Tech%20Lab%20-%20Consent%20string%20and%20vendor%20list%20formats%20v2.md",
     "md", 10_000),
    ("cn_internet_ad_regulation", "samr_press_release_v2",
     "https://www.samr.gov.cn/xw/zj/art/2023/art_c1da91e5b59041e2bc54ed1bc1a40a07.html",
     "html", 3_000),
    ("ftc_commercial_surveillance", "ftc_anpr_wayback_html",
     "https://web.archive.org/web/2023id_/https://www.ftc.gov/system/files/ftc_gov/pdf/Commercial-Surveillance-and-Data-Security-NPRM.pdf",
     "pdf", 100_000),
    ("movielens_small", "grouplens_data_explanation_html",
     "https://files.grouplens.org/datasets/movielens/ml-latest-small-README.html",
     "html", 3_000),
    ("microsoft_advertising", "ms_ads_policies_alt",
     "https://help.ads.microsoft.com/#apex/3/en/56822/-1",
     "html", 3_000),
    ("apache_iceberg", "apache_arrow_columnar_html",
     "https://arrow.apache.org/docs/format/Columnar.html",
     "html", 30_000),
    ("schema_org_vocab", "schema_org_action_types",
     "https://schema.org/Action",
     "html", 20_000),
    ("iab_techlab", "us_mspa_overview",
     "https://iabtechlab.com/standards/u-s-multi-state-privacy-agreement-mspa/",
     "html", 5_000),
]


def main() -> int:
    print(f"[retry] {len(RETRY_TARGETS)} targets", flush=True)
    results = []
    for i, (sid, key, url, kind, mb) in enumerate(RETRY_TARGETS, 1):
        if sid not in DOCUMENT_LAYERS:
            print(f"  [{i:>2}/{len(RETRY_TARGETS)}] {sid}/{key} -> SKIP unknown source", flush=True)
            results.append({"source_id": sid, "slice_key": key, "status": "unfetchable",
                            "reason": "unknown_source_id_in_DOCUMENT_LAYERS"})
            continue
        ensure_dir(SCENARIO_DIR / "output" / "documents")
        rec = fetch_one(sid, key, url, kind, mb)
        status = rec.get("status")
        size = rec.get("bytes", 0)
        if status in ("ok", "wayback", "already_present"):
            print(f"  [{i:>2}/{len(RETRY_TARGETS)}] {sid}/{key}: {status} ({size/1000:.1f} KB)", flush=True)
        else:
            print(f"  [{i:>2}/{len(RETRY_TARGETS)}] {sid}/{key}: {status} - {rec.get('reason','')}", flush=True)
        _append_manifest(sid, rec)
        results.append(rec)
        time.sleep(0.6)

    ok = [r for r in results if r.get("status") in ("ok", "wayback", "already_present")]
    bad = [r for r in results if r.get("status") == "unfetchable"]
    total_bytes = sum(r.get("bytes", 0) for r in ok)
    print(f"\n[retry summary] captured {len(ok)}/{len(results)} "
          f"({total_bytes/1_000_000:.1f} MB); unfetchable {len(bad)}", flush=True)
    for r in bad:
        print(f"  unfetchable: {r.get('source_id')}/{r.get('slice_key')} - {r.get('reason','')}",
              flush=True)

    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_corpus_retry_report.json"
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
