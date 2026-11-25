
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path

import requests

from _common import (
    SCENARIO_DIR,
    DOCS_DIR,
    DOCUMENT_LAYERS,
    USER_AGENT,
    docs_dir,
    ensure_dir,
)

TARGETS: list[tuple[str, str, str, str]] = [
    ("avazu_ctr", "kaggle_competition_overview",
     "https://www.kaggle.com/c/avazu-ctr-prediction/overview",
     "html"),
    ("avazu_ctr", "kaggle_data_description",
     "https://www.kaggle.com/c/avazu-ctr-prediction/data",
     "html"),
    ("avazu_ctr", "reczoo_avazu_x1_card",
     "https://huggingface.co/datasets/reczoo/Avazu_x1",
     "html"),

    ("mind_news_rec", "mind_landing",
     "https://msnews.github.io/",
     "html"),
    ("mind_news_rec", "mind_acl2020_paper_landing",
     "https://aclanthology.org/2020.acl-main.331/",
     "html"),
    ("mind_news_rec", "reczoo_mind_small_x1_card",
     "https://huggingface.co/datasets/reczoo/MIND_small_x1",
     "html"),

    ("movielens_small", "grouplens_dataset_overview",
     "https://grouplens.org/datasets/movielens/",
     "html"),
    ("movielens_small", "hf_card",
     "https://huggingface.co/datasets/johnidouglas/movie_lens_small_latest",
     "html"),

    ("amazon_query_product", "esci_github_readme",
     "https://raw.githubusercontent.com/amazon-science/esci-data/main/README.md",
     "md"),
    ("amazon_query_product", "esci_sigir22_paper_landing",
     "https://arxiv.org/abs/2206.06588",
     "html"),

    ("fdroid_catalog", "fdroid_docs_index",
     "https://f-droid.org/en/docs/",
     "html"),
    ("fdroid_catalog", "fdroid_repo_format",
     "https://f-droid.org/en/docs/All_our_APIs/",
     "html"),

    ("itunes_search_api", "search_api_overview",
     "https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/Searching.html",
     "html"),
    ("itunes_search_api", "search_api_parameters",
     "https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/UnderstandingSearchResults.html",
     "html"),

    ("iab_audience_taxonomy", "github_taxonomies_readme",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/README.md",
     "md"),
    ("iab_content_taxonomy", "github_taxonomies_readme",
     "https://raw.githubusercontent.com/InteractiveAdvertisingBureau/Taxonomies/main/README.md",
     "md"),
]


def _sha16(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()[:16]


def _ext(kind: str) -> str:
    return {
        "html": "html",
        "md":   "md",
        "pdf":  "pdf",
        "json": "json",
    }.get(kind, kind)


def _fetch(url: str, kind: str) -> tuple[bytes, int, str | None]:
    try:
        resp = requests.get(
            url, timeout=60,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            allow_redirects=True,
        )
    except Exception as exc:
        return b"", 0, f"requests_exception: {exc}"
    if resp.status_code >= 400:
        return resp.content, resp.status_code, f"http_{resp.status_code}"
    return resp.content, resp.status_code, None


def _wayback(url: str) -> str | None:
    api = f"https://archive.org/wayback/available?url={url}"
    try:
        r = requests.get(api, timeout=30,
                         headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        snap = r.json().get("archived_snapshots", {}).get("closest")
        if snap and snap.get("available"):
            return snap["url"].replace("/http", "id_/http").replace("/https", "id_/https")
    except Exception:
        return None
    return None


def fetch_all() -> dict:
    by_source: dict[str, list[dict]] = {}
    for source_id, slice_key, url, kind in TARGETS:
        if source_id not in DOCUMENT_LAYERS:
            print(f"  [skip] {source_id}: no DOCUMENT_LAYERS mapping", flush=True)
            continue
        out_dir = ensure_dir(docs_dir(source_id))
        fname = f"{slice_key}.{_ext(kind)}"
        out_path = out_dir / fname

        if out_path.exists() and out_path.stat().st_size > 0:
            blob = out_path.read_bytes()
            rec = {
                "source_id": source_id,
                "slice_key": slice_key,
                "status": "already_present",
                "url": url,
                "path": str(out_path.relative_to(SCENARIO_DIR)),
                "kind": kind,
                "bytes": len(blob),
                "sha16": _sha16(blob),
                "retrieved_at": dt.datetime.fromtimestamp(
                    out_path.stat().st_mtime, tz=dt.timezone.utc).isoformat(),
            }
            by_source.setdefault(source_id, []).append(rec)
            print(f"  [keep] {source_id}/{slice_key}", flush=True)
            continue

        print(f"  [fetch] {source_id}/{slice_key} <- {url}", flush=True)
        blob, status, reason = _fetch(url, kind)
        now = dt.datetime.now(dt.timezone.utc).isoformat()

        if reason:
            wb = _wayback(url)
            if wb:
                print(f"    [wayback] {wb}", flush=True)
                blob, status, reason = _fetch(wb, kind)
                if not reason:
                    out_path.write_bytes(blob)
                    by_source.setdefault(source_id, []).append({
                        "source_id": source_id,
                        "slice_key": slice_key,
                        "status": "wayback",
                        "url": wb,
                        "primary_url": url,
                        "path": str(out_path.relative_to(SCENARIO_DIR)),
                        "kind": kind,
                        "bytes": len(blob),
                        "sha16": _sha16(blob),
                        "retrieved_at": now,
                    })
                    time.sleep(0.5)
                    continue
            by_source.setdefault(source_id, []).append({
                "source_id": source_id,
                "slice_key": slice_key,
                "status": "unfetchable",
                "url": url,
                "kind": kind,
                "reason": reason,
                "retrieved_at": now,
            })
            continue

        out_path.write_bytes(blob)
        by_source.setdefault(source_id, []).append({
            "source_id": source_id,
            "slice_key": slice_key,
            "status": "ok",
            "url": url,
            "path": str(out_path.relative_to(SCENARIO_DIR)),
            "kind": kind,
            "bytes": len(blob),
            "sha16": _sha16(blob),
            "retrieved_at": now,
        })
        time.sleep(0.5)

    summary = {}
    for source_id, records in by_source.items():
        out_dir = docs_dir(source_id)
        manifest_path = out_dir / "_manifest.jsonl"
        existing: dict[str, dict] = {}
        if manifest_path.exists():
            for line in manifest_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                    existing[r.get("slice_key", "")] = r
                except json.JSONDecodeError:
                    continue
        for r in records:
            existing[r["slice_key"]] = r
        with open(manifest_path, "w", encoding="utf-8") as fh:
            for k in sorted(existing.keys()):
                fh.write(json.dumps(existing[k], ensure_ascii=False) + "\n")
        summary[source_id] = {
            "captured": sum(1 for r in records if r["status"] in ("ok", "wayback")),
            "already_present": sum(1 for r in records if r["status"] == "already_present"),
            "unfetchable": sum(1 for r in records if r["status"] == "unfetchable"),
        }
    return summary


def main() -> int:
    print("[docs] fetching dataset companion documents", flush=True)
    summary = fetch_all()
    report = {
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "summary": summary,
    }
    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_dataset_docs_report.json"
    ensure_dir(report_path.parent)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                           encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
