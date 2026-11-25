
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

SCENARIO_ID = "terminal_search_ad_recommendation"

SCENARIO_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = SCENARIO_DIR / "output"
CACHE_DIR = SCENARIO_DIR / "cache"
DOCS_DIR = OUTPUT_DIR / "documents"
DATA_DIR = OUTPUT_DIR / "datasets"
SCHEMA_DIR = OUTPUT_DIR / "schema"
SQLITE_DIR = OUTPUT_DIR / "sqlite"
SUMMARY_DIR = OUTPUT_DIR / "summary"

DB_PATH = SQLITE_DIR / f"{SCENARIO_ID}.sqlite"

DATASET_LAYERS: dict[str, str] = {
    "avazu_ctr":              "ad_event",
    "mind_news_rec":          "content_interaction",
    "movielens_small":        "content_interaction",
    "amazon_query_product":   "search_query",
    "fdroid_catalog":         "app_catalog",
    "itunes_search_api":      "app_catalog",
    "iab_audience_taxonomy":  "audience_taxonomy",
    "iab_content_taxonomy":   "audience_taxonomy",
}

DOCUMENT_LAYERS: dict[str, str] = {
    "openrtb_spec":               "industry_reference",
    "iab_audience_taxonomy":      "audience_taxonomy",
    "iab_content_taxonomy":       "audience_taxonomy",
    "google_ads_help":            "platform_policy",
    "apple_search_ads_help":      "platform_policy",
    "huawei_appgallery_dev":      "platform_policy",
    "cac_personal_info":          "regulation",
    "cn_internet_ad_regulation":  "regulation",
    "apple_att_framework":        "regulation",
    "gdpr_adtech_guidance":       "regulation",
    "alibaba_onedata":            "methodology_reference",
    "huawei_datagov":             "methodology_reference",
    "dbt_docs":                   "methodology_reference",
    "feast_docs":                 "methodology_reference",
    "avazu_ctr":                  "ad_event",
    "mind_news_rec":              "content_interaction",
    "movielens_small":            "content_interaction",
    "amazon_query_product":       "search_query",
    "fdroid_catalog":             "app_catalog",
    "itunes_search_api":          "app_catalog",
    "iab_techlab":                "industry_reference",
    "w3c_ietf_specs":             "industry_reference",
    "google_privacy_sandbox":     "platform_policy",
    "apple_dev_docs":             "platform_policy",
    "microsoft_advertising":      "platform_policy",
    "meta_marketing_api":         "platform_policy",
    "amazon_ads":                 "platform_policy",
    "tiktok_ads":                 "platform_policy",
    "eu_ai_act":                  "regulation",
    "eu_dsa_dma":                 "regulation",
    "us_state_privacy":           "regulation",
    "coppa_ftc":                  "regulation",
    "ftc_commercial_surveillance":"regulation",
    "uk_online_safety":           "regulation",
    "china_cybersec_law":         "regulation",
    "apache_iceberg":             "methodology_reference",
    "delta_lake":                 "methodology_reference",
    "schema_org_vocab":           "methodology_reference",
}


def tables_dir(source_id: str) -> Path:
    layer = DATASET_LAYERS[source_id]
    return DATA_DIR / layer / "tables" / source_id


def raw_dir(source_id: str) -> Path:
    layer = DATASET_LAYERS[source_id]
    return DATA_DIR / layer / "raw" / source_id


def docs_dir(source_id: str) -> Path:
    layer = DOCUMENT_LAYERS[source_id]
    return DOCS_DIR / layer / source_id

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
    "(datacollect-bot; +https://example.org/datacollect)"
)


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def http_get(url: str, *, timeout: int = 60, retries: int = 3, backoff: float = 2.0) -> requests.Response:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            resp = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
                allow_redirects=True,
            )
            resp.raise_for_status()
            return resp
        except Exception as exc:
            last_exc = exc
            sleep = backoff ** attempt
            time.sleep(sleep)
    raise RuntimeError(f"http_get failed for {url}: {last_exc}")


def fetch_to_file(url: str, dst: Path, *, binary: bool = False) -> dict[str, Any]:
    ensure_dir(dst.parent)
    resp = http_get(url)
    mode = "wb" if binary else "w"
    content: bytes | str = resp.content if binary else resp.text
    with open(dst, mode, encoding=None if binary else "utf-8") as fh:
        fh.write(content)
    sha = hashlib.sha256(resp.content).hexdigest()
    return {
        "url": url,
        "saved_to": str(dst.relative_to(SCENARIO_DIR)),
        "bytes": len(resp.content),
        "sha256": sha,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": resp.status_code,
    }


def write_manifest(source_id: str, layer: str, entries: list[dict[str, Any]], *, extra: dict | None = None) -> Path:
    manifest_dir = OUTPUT_DIR / "documents" / layer
    ensure_dir(manifest_dir)
    manifest_path = manifest_dir / f"{source_id}.manifest.json"
    payload = {
        "source_id": source_id,
        "layer": layer,
        "scenario_id": "terminal_search_ad_recommendation",
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "entries": entries,
    }
    if extra:
        payload.update(extra)
    manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_path


def domain_of(url: str) -> str:
    return urlparse(url).netloc
