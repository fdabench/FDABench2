
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import SUMMARY_DIR, ensure_dir

PHASE_1_SOURCES: list[str] = [
    "iab_audience_taxonomy",
    "iab_content_taxonomy",
    "openrtb_spec",
    "google_ads_help",
    "apple_search_ads_help",
    "huawei_appgallery_dev",
    "cn_internet_ad_regulation",
    "cac_personal_info",
    "apple_att_framework",
    "gdpr_adtech_guidance",
    "alibaba_onedata",
    "huawei_datagov",
    "dbt_docs",
    "feast_docs",
]

PHASE_2_SOURCES: list[str] = [
    "fdroid_catalog",
    "itunes_search_api",
    "iab_audience_taxonomy",
    "iab_content_taxonomy",
    "movielens_small",
    "amazon_query_product",
    "mind_news_rec",
    "avazu_ctr",
    "criteo_attribution",
]


def dispatch(source_id: str) -> dict:
    from fetch_documents import REGISTRY as DOCS
    from load_datasets import REGISTRY as DATA

    registry = {**DOCS, **DATA}
    if source_id not in registry:
        return {"source_id": source_id, "status": "unknown_source"}
    fn = registry[source_id]
    try:
        result = fn()
        result.setdefault("source_id", source_id)
        result.setdefault("status", "ok")
        return result
    except NotImplementedError as exc:
        return {"source_id": source_id, "status": "skipped", "reason": str(exc)}
    except Exception as exc:
        return {"source_id": source_id, "status": "failed", "error": repr(exc)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", type=int, choices=[1, 2])
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    if args.list:
        print("Phase 1 sources:")
        for s in PHASE_1_SOURCES:
            print(f"  - {s}")
        print("Phase 2 sources:")
        for s in PHASE_2_SOURCES:
            print(f"  - {s}")
        return 0

    if args.only:
        targets = args.only
    elif args.phase == 1:
        targets = PHASE_1_SOURCES
    elif args.phase == 2:
        targets = PHASE_2_SOURCES
    else:
        targets = PHASE_1_SOURCES

    started = dt.datetime.now(dt.timezone.utc).isoformat()
    results = []
    for source_id in targets:
        print(f"[bootstrap] {source_id} ...", flush=True)
        r = dispatch(source_id)
        print(f"[bootstrap] {source_id} -> {r.get('status')}", flush=True)
        results.append(r)

    summary = {
        "scenario_id": "terminal_search_ad_recommendation",
        "started_at": started,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "targets": targets,
        "results": results,
        "tally": {
            "ok": sum(1 for r in results if r.get("status") == "ok"),
            "skipped": sum(1 for r in results if r.get("status") == "skipped"),
            "failed": sum(1 for r in results if r.get("status") == "failed"),
            "unknown": sum(1 for r in results if r.get("status") == "unknown_source"),
        },
    }
    ensure_dir(SUMMARY_DIR)
    out = SUMMARY_DIR / f"bootstrap_run_{started.replace(':', '').replace('-', '').split('.')[0]}.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[bootstrap] summary written to {out}")
    return 0 if summary["tally"]["failed"] == 0 else 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent))
    sys.exit(main())
